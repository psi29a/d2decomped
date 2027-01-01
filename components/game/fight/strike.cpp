// SPDX-License-Identifier: GPL-3.0-or-later
// Fight (fight.hpp): fighters, swings and blows: who hits whom, for what, and the skill
// sequences. The rest is in this directory.
#include "fight.hpp"

#include "ai.hpp"
#include "ai/units.hpp"
#include "character.hpp"
#include "cues.hpp"
#include "gamedata.hpp"
#include "internal.hpp"
#include "item_text.hpp"
#include "level.hpp"
#include "log.hpp"
#include "skill_text.hpp"
#include "spawning.hpp"

#include <charge.hpp>
#include <click_spot.hpp>
#include <combat.hpp>
#include <d2s.hpp>
#include <d2s_items.hpp>
#include <drink.hpp>
#include <hand_pick.hpp>
#include <hit_records.hpp>
#include <item_events.hpp>
#include <item_price.hpp>
#include <monsters.hpp>
#include <montypes.hpp>
#include <overlays.hpp>
#include <per_level.hpp>
#include <pets.hpp>
#include <points.hpp>
#include <rules.hpp>
#include <sequences.hpp>
#include <shrines.hpp>
#include <skills.hpp>
#include <sound_ids.hpp>
#include <uniques.hpp>
#include <wear.hpp>

#include <algorithm>
#include <array>
#include <cctype>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstdlib>
#include <format>
#include <functional>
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

// FUN_005541b0 == 0 for monsters: not gone and not in DT (0) or DD (12).
bool mode_live(const Monster& monster) {
    return !monster.gone && monster.mode != "DT" && monster.mode != "DD";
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

}  // namespace

// The player as combat sees them: item stats summed like the char
// panel's (worn, charms, what's socketed), the weapon and shield worn,
// the panel's defense and resistances; the passives' stats (`passives`):
// those with no passiveitype join the sum, a mastery (342..344) only
// when the weapon is its type, the best one (FUN_00645830), Weapon Block
// (348) with two claws when either hand is (FUN_0057dca0, class HT2);
// the set bonuses (set_bonus_props, set_props); nothing from a broken item.

// Throwing a throwable with Throw, Left Hand Throw or Double Throw, the
// throw masteries (345..347) count in the melee ones' place
// (FUN_00645720).
auto Fight::player_fighter(d2d::rules::Fighter* kick ,
                                                     const d2d::rules::StatSum* states ,
                                                     const std::vector<d2d::rules::PassiveStat>* passives ,
                                                     d2d::rules::StatSum* sum_out ,
                                                     const d2d::d2s::Item* only_hand , bool melee ) const -> d2d::rules::Fighter {
        using namespace d2d::d2s;
        d2d::rules::StatSum sum = states ? *states : d2d::rules::StatSum{}, weapon_sum{};
        const d2d::d2s::Item *weapon = nullptr, *shield = nullptr, *boots = nullptr;
        auto add = [](d2d::rules::StatSum& into, const std::vector<d2d::d2s::ItemProp>& props) {
            for (const auto& prop : props) if (prop.stat >= 0 && std::size_t(prop.stat) < into.size()) into[std::size_t(prop.stat)] += prop.value;
        };
        for (const auto& item : actor->character.items) {
            if (!gear_active(item)) continue;
            const bool worn = item.location == d2d::d2s::item_location::kEquipped;
            const bool in_hand = worn && (item.slot == d2d::d2s::body_location::kRightArm || item.slot == d2d::d2s::body_location::kLeftArm);
            if (only_hand && in_hand && &item != only_hand) {
                const auto info = game_data->rules.item_info.find(item.code);
                if (info != game_data->rules.item_info.end() && info->second.kind == 2) continue;
            }
            add(sum, item.props);
            for (const auto& socketed : item.socketed_items) add(sum, socket_props(*game_data, item, socketed));
            add(sum, set_bonus_props(*game_data, actor->character.items, item));
            if (worn && item.slot == d2d::d2s::body_location::kFeet) boots = &item;
            if (!worn || (item.slot != d2d::d2s::body_location::kRightArm && item.slot != d2d::d2s::body_location::kLeftArm)) continue;
            const auto found = game_data->rules.item_base.find(item.code);
            const auto info = game_data->rules.item_info.find(item.code);
            if (found == game_data->rules.item_base.end() || info == game_data->rules.item_info.end()) continue;
            if (info->second.kind == 2 && (!weapon || item.slot == d2d::d2s::body_location::kRightArm) && (!only_hand || &item == only_hand)) weapon = &item;
            if (info->second.kind == 1 && found->second.block > 0) shield = &item;
        }
        add(sum, set_props(*game_data, actor->character.items));
        // Throwing (FUN_00645720): a throwable in hand and the skill in use ranged
        // (range 2) with an itypea1 of thro (type 0x30).
        const auto* in_use = game_data->skills.get(actor->attack_skill);
        const bool throwing = !melee && weapon && throwable(*game_data, weapon->code) && in_use && in_use->range == "rng" && !in_use->itypea1.empty()
                           && d2d::rules::type_is(game_data->rules, in_use->itypea1, "thro");
        if (passives) {
            const auto type_of = [&](const d2d::d2s::Item& item) {
                const auto found = game_data->rules.item_info.find(item.code);
                return found == game_data->rules.item_info.end() ? std::string{} : found->second.type;
            };
            std::vector<std::string> hands;                  // the types in slots 4 / 5
            for (const auto& item : actor->character.items)
                if (item.location == d2d::d2s::item_location::kEquipped && (item.slot == d2d::d2s::body_location::kRightArm || item.slot == d2d::d2s::body_location::kLeftArm)) hands.push_back(type_of(item));
            const auto is_type = [&](const std::string& type, const std::string& want) { return d2d::rules::type_is(game_data->rules, type, want); };
            const bool claws2 = hands.size() == 2 && is_type(hands[0], "h2h") && is_type(hands[1], "h2h");
            // Throwing, the throw masteries (345..347) stand in for the melee ones,
            // the best whose type fits.
            const int first = throwing ? kPassiveMasteryThrowToHit : kPassiveMasteryMeleeToHit;
            std::array<std::int64_t, 4> best{};              // 342 (345), 343 (346), 344 (347), 348
            for (const auto& passive : *passives) {
                if (passive.stat < 0 || std::size_t(passive.stat) >= sum.size()) continue;
                if (passive.itype.empty()) { sum[std::size_t(passive.stat)] += passive.value; continue; }
                const std::size_t mastery = passive.stat >= first && passive.stat <= first + 2 ? std::size_t(passive.stat - first)
                                            : passive.stat == kPassiveWeaponBlock ? 3 : 4;
                if (mastery == 4) continue;
                const bool fits = mastery < 3 ? weapon && is_type(type_of(*weapon), passive.itype)
                                        : claws2 && std::ranges::any_of(hands, [&](const auto& hand_type) { return is_type(hand_type, passive.itype); });
                if (fits) best[mastery] = std::max<std::int64_t>(best[mastery], passive.value);
            }
            for (std::size_t k = 0; k < 3; ++k) sum[kPassiveMasteryMeleeToHit + k] += best[k];
            sum[kPassiveWeaponBlock] += best[3];
        }
        if (weapon) {                                        // its own enhanced damage (op 13), sockets included
            add(weapon_sum, weapon->props);
            for (const auto& item : weapon->socketed_items) add(weapon_sum, socket_props(*game_data, *weapon, item));
        }
        // The per-level stats (ItemStatCost op 2) onto their targets, from the whole sum; the kick's and the
        // panel's base below take theirs again from what's left with the weapon's stats off (FUN_006266c0
        // recomputes a target as its source changes). Their maxima are panel_stats'.
        const std::int64_t clvl = actor->character.stats.get(kLevel);
        const d2d::rules::StatSum unfolded = kick ? sum : d2d::rules::StatSum{};
        d2d::rules::add_per_level(sum, clvl);
        if (sum_out) *sum_out = sum;
        const auto fighter_stats = [](const d2d::rules::StatSum& gear) {
            d2d::rules::StatSum stats = gear;                // the record's own copy, adjusted
            // FUN_0057b7d0 reads stat 101 before stat 59: Venom's override
            // is the duration of all poison on the player's melee record.
            // Without it, stat 59 over poison_count (326: one a poison mod)
            // when that's over 1 (0x57bb9b..: the length, averaged).
            if (stats[kPoisonOverrideLength] > 0) stats[kPoisonLength] = stats[kPoisonOverrideLength];
            else if (stats[kPoisonCount] > 1) stats[kPoisonLength] /= stats[kPoisonCount];
            return stats;
        };
        const auto& resistances = actor->character.panel.res;                        // panel: fire, cold, lightning, poison
        const auto& gains = game_data->class_gains[std::size_t(std::max(actor->character.character_class, 0))];
        const std::array<int, 4> res{ int(resistances[0]), int(resistances[2]), int(resistances[1]), int(resistances[3]) };
        const Item* other_hand = nullptr;                    // the other hand's item, whatever it is, broken too (FUN_0063d340)
        for (const auto& item : actor->character.items)
            if (&item != weapon && item.location == d2d::d2s::item_location::kEquipped
                && (item.slot == d2d::d2s::body_location::kRightArm || item.slot == d2d::d2s::body_location::kLeftArm)) other_hand = &item;
        auto fighter = d2d::rules::make_fighter(game_data->rules, weapon, shield, fighter_stats(sum), weapon_sum, actor->character.stats, gains,
                                          int(actor->character.panel.defense), res, boots, throwing, other_hand,
                                          actor->character.character_class == d2d::d2s::kBarbarian);
        // The other hand's weapon keeps its own stats 17 / 18 too (op 13): not the unit's.
        if (weapon && other_hand && !only_hand && gear_active(*other_hand))
            if (const auto info = game_data->rules.item_info.find(other_hand->code); info != game_data->rules.item_info.end() && info->second.kind == 2) {
                d2d::rules::StatSum other{};
                add(other, other_hand->props);
                for (const auto& socketed : other_hand->socketed_items) add(other, socket_props(*game_data, *other_hand, socketed));
                fighter.unit_min_pct -= int(other[kMinDamagePercent]);
                fighter.unit_max_pct -= int(other[kMaxDamagePercent]);
            }
        constexpr std::array<std::size_t, 4> kFromPanel{ 0, 2, 1, 3 };   // the panel's order: fire, cold, lightning, poison
        for (std::size_t k = 0; k < 4; ++k) {                              // the totals and caps for a state's lowering (add_resist)
            fighter.res_total[k] = int(actor->character.panel.res_raw[kFromPanel[k]]);
            fighter.res_max[k] = int(actor->character.panel.res_cap[kFromPanel[k]]);
        }
        // A missile's record (FUN_0064a930) takes stat 101 when over 0, else stat 59 as it is: no poison_count.
        const auto record_length = [](const d2d::rules::StatSum& stats) { return int(stats[kPoisonOverrideLength] > 0 ? stats[kPoisonOverrideLength] : stats[kPoisonLength]); };
        fighter.record_poison_len = record_length(sum);
        fighter.record_poison_count = sum[kPoisonOverrideLength] > 0 ? 0 : int(sum[kPoisonCount]);
        {   // The swing starts by the weapon in hand: slot 4 else slot 5, a weapon, not broken and its requirements met (FUN_0063c9b0 -> FUN_0062a4e0,
            // the `weapon` chosen above), else nothing.
            const auto base = weapon ? game_data->rules.item_base.find(weapon->code) : game_data->rules.item_base.end();
            if (!weapon || base != game_data->rules.item_base.end())
                fighter.attack_start = d2d::rules::attack_start_frame(actor->character.character_class, weapon ? std::string_view(base->second.wclass) : std::string_view{});
            fighter.bow = weapon && base != game_data->rules.item_base.end() && base->second.wclass == "bow";   // FUN_00623c60 1
        }
        {                                                    // poison length reduction: the panel's difficulty penalty, no max stat so at most 75 (FUN_0057be00)
            const int diff = actor->character.header.active_difficulty();
            const std::int64_t penalty = actor->character.header.expansion() ? game_data->resist_penalty[std::size_t(diff)] : std::array<std::int64_t, 3>{ 0, -20, -50 }[std::size_t(diff)];
            fighter.plr = int(std::clamp<std::int64_t>(sum[kPoisonLengthReduction] + penalty, -100, 75));
        }
        fighter.half_freeze = sum[kHalfFreezeDuration] > 0; fighter.cannot_freeze = sum[kCannotBeFrozen] > 0;
        if (kick) {                                          // the weapon's stats off, its attack rating kept
            auto bare = unfolded;
            for (std::size_t i = 0; i < bare.size(); ++i) bare[i] -= weapon_sum[i];
            auto weapon_off = bare;                              // the panel's: the wielded weapon alone off (FUN_004e9040 -> FUN_00627910)
            d2d::rules::add_per_level(weapon_off, clvl);
            // FUN_00646280 (0x646300..): the other hand's item too when it is a weapon (type 0x2d), usable and its
            // stats on (FUN_00629bb0, FUN_0062a4e0, FUN_00625820), as FUN_004ebb50 does.
            for (const auto& item : actor->character.items) {
                if (&item == weapon || item.location != d2d::d2s::item_location::kEquipped || !gear_active(item)) continue;
                if (item.slot != d2d::d2s::body_location::kRightArm && item.slot != d2d::d2s::body_location::kLeftArm) continue;
                const auto info = game_data->rules.item_info.find(item.code);
                if (info == game_data->rules.item_info.end() || !d2d::rules::type_is(game_data->rules, info->second.type, "weap")) continue;
                d2d::rules::StatSum other{};
                add(other, item.props);
                for (const auto& socketed : item.socketed_items) add(other, socket_props(*game_data, item, socketed));
                for (std::size_t i = 0; i < bare.size(); ++i) bare[i] -= other[i];
            }
            d2d::rules::add_per_level(bare, clvl);
            *kick = d2d::rules::make_fighter(game_data->rules, nullptr, shield, fighter_stats(bare), {}, actor->character.stats, gains,
                                             int(actor->character.panel.defense), res, boots);
            kick->record_poison_len = record_length(bare);
            kick->record_poison_count = bare[kPoisonOverrideLength] > 0 ? 0 : int(bare[kPoisonCount]);
            // The panel's base (descatt 5): only the wielded weapon's stats off (FUN_00627910 in FUN_004e9040),
            // so the other hand's to-hit stays in it; the kick itself has both off.
            fighter.ar_base_bare = d2d::rules::make_fighter(game_data->rules, nullptr, shield, fighter_stats(weapon_off), {}, actor->character.stats, gains,
                                                            int(actor->character.panel.defense), res, boots).ar_base;
            kick->ar_base = fighter.ar_base; kick->ar_pct = fighter.ar_pct; kick->attack_rating = fighter.attack_rating;
            kick->kick_pct = fighter.kick_pct;
            kick->item_slow = fighter.item_slow;   // its gear's item_slow events read the unit's whole stat, the weapon's in
        }
        return fighter;
    }

// A friendly aura (srvdofunc 65, FUN_005cf010) puts its aurastate and
// aurastats on the player (and allies within aurarangecalc subtiles)
// the same way; its hitpoints (Prayer) heal on each pulse instead.
// The merc's (an Act 2 merc's Prayer, Defiance, Might, ...) does the
// same for the player and itself, and the player's and a totem's for
// the merc (friendly_auras); a resist aura's cap is the panel's max
// resist. The self states' aurastats are stats on the player
// (FUN_005c6cc0): they join the item stats, so toblock (20),
// damageresist (36) and the rest go through make_fighter; defense %
// (171 skill_armor_percent, 182 armor_override_percent after it)
// applies to the panel defense. attackrate (68) is SIAS
// (Fighter::sias, raw) and velocitypercent (67) is added after the
// FRW's diminishing (FUN_00623f50).
// Venom's skill_poison_override_length (101) replaces poisonlength (59)
// before make_fighter, as FUN_0057b7d0 reads it for a nonzero poison field.
// Every aurastat and passivestat of the class skills is read (checked 2026-11-28 against Skills.txt and the
// getters in game.exe) but lifedrainmaxdam (61: no reader in game.exe) and bonearmormax (133: only the
// client's FUN_004d8b90 / FUN_004d8e60, which stage the state's overlays by bonearmor against its thirds,
// stat 0x163: Hero::absorb_max, the View's armor_max, rules::ArmorOverlays).
// The player's other_animrate (69): 100 (FUN_00460bf0) plus the self states', the friendly auras' and a
// boss's enemy aura's (FUN_005c6cc0 and FUN_005cedc0 write a 68 as 69 too) and chill's -50 (FUN_0057af80),
// its stance's pace (FUN_00623f50: NU, TN reach its last branch, 15..175 %); a curse's 68 is 68's alone.
auto Fight::update_fighters(std::uint32_t now_ms) -> void {
        using namespace d2d::d2s;
        std::erase_if(actor->self_states, [&](const SelfState& state) { return now_ms >= state.until; });
        d2d::rules::StatSum st_sum{};
        const auto env = calc_env();
        const auto active_friendly = friendly_auras(actor->player.x, actor->player.y);
        const auto* own_aura = actor->aura > 0 ? game_data->skills.get(actor->aura) : nullptr;
        const int own_aura_lvl = own_aura && own_aura->aura ? (skill_level ? skill_level(actor->aura) : 1) : 0;
        // The player's own enemy auras (do 66 / 81): its own and its gear's, one a state, the higher level's.
        std::vector<std::pair<const d2d::rules::Skill*, int>> own_enemy;
        const auto add_own_enemy = [&](const d2d::rules::Skill* skill, int lvl) {
            if (!skill || lvl < 1 || (skill->srvdofunc != ServerDoFunction::kEnemyAura && skill->srvdofunc != ServerDoFunction::kHolyFreeze)) return;
            const auto held = std::ranges::find_if(own_enemy, [&](const auto& had) { return had.first->aurastate == skill->aurastate; });
            if (held == own_enemy.end()) own_enemy.emplace_back(skill, lvl);
            else if (lvl > held->second) *held = { skill, lvl };
        };
        if (own_aura && own_aura->aura) add_own_enemy(own_aura, own_aura_lvl);
        for (const auto& worn : actor->gear_auras)
            if (!worn.merc && worn.on()) add_own_enemy(game_data->skills.get(worn.skill), worn.level);
        const auto has_active_state = [&](std::string_view name) {
            if (own_aura && own_aura_lvl >= 1 && own_aura->aurastate == name) return true;
            if (std::ranges::any_of(own_enemy, [&](const auto& held) { return held.first->aurastate == name; })) return true;
            for (const auto& aura : active_friendly) {
                const std::string_view aura_state = !aura.skill->auratarget.empty() ? aura.skill->auratarget : aura.skill->aurastate;
                if (aura_state == name || aura.skill->aurastate == name) return true;
            }
            for (const auto& state : actor->self_states)
                if (const auto* skill = game_data->skills.get(state.skill); skill && skill->aurastate == name) return true;
            return false;
        };
        // 0x56dfa0: each skill's passive state.
        const auto passives = d2d::rules::passive_stats(game_data->skills, env, has_active_state);
        actor->character.panel = panel_stats(*game_data, actor->character.header, actor->character.items, actor->character.stats, &passives);
        auto states = actor->self_states;
        if (now_ms < actor->marks[0].until) states.push_back({ actor->marks[0].skill, actor->marks[0].level, actor->marks[0].until });
        for (const auto& state : states) {
            const auto* skill = game_data->skills.get(state.skill);
            if (!skill) continue;
            if (skill->srvdofunc == ServerDoFunction::kCloakOfShadows) {
                // FUN_005d6630 puts passivestat1..5 (item_armor_percent = +ln78) on the caster's
                // cloak_of_shadows state (0x5d66df..0x5d677d); aurastat1..6 (-min(ln56, 95)) goes on cloaked enemies.
                for (std::size_t i = 0; i < skill->passive_stat.size(); ++i) {
                    const int id = skill->passive_stat[i];
                    if (id < 0 || id == kLife || std::size_t(id) >= st_sum.size()) continue;
                    const auto value = d2d::rules::eval_calc(game_data->skills, skill->passive_calc[i], env, skill->id, state.level);
                    if (i > 0 && value == 0) continue;
                    st_sum[std::size_t(id)] += value;
                }
                continue;
            }
            for (std::size_t i = 0; i < skill->aurastat.size(); ++i)
                if (const int id = skill->aurastat[i]; id >= 0 && id != kLife && std::size_t(id) < st_sum.size()) {
                    const auto value = state_stat(*skill, state, i, env);
                    st_sum[std::size_t(id)] += value;
                    if (id == kAttackRate) st_sum[kOtherAnimRate] += value;   // FUN_005c6cc0: 0x44 also as 0x45
                }
        }
        // An aura's list on the player (FUN_005cedc0, rules::aura_list): its stats set, velocitypercent and
        // attackrate no lower than a player's cold effect (FUN_0057af30: -50), attackrate as other_animrate too.
        constexpr int kPlayerColdFloor = -50;
        const auto aura_values = [&](const d2d::rules::Skill& skill, const d2d::rules::CalcEnv& aura_env, int lvl) {
            std::array<int, 6> values{};
            for (std::size_t i = 0; i < skill.aurastat.size(); ++i) values[i] = d2d::rules::eval_calc(game_data->skills, skill.aura_calc[i], aura_env, skill.id, lvl);
            return d2d::rules::aura_list(skill.aurastat, values, kPlayerColdFloor);
        };
        // A boss's Holy Freeze over the player: the one list its pulse put (Hero::boss_aura, monster_auras:
        // FUN_005d07c0 -> FUN_005cedc0 -> FUN_0056e970, after the walk's area_reach and aurafilter), till the
        // frame after that boss's next pulse. Its velocitypercent, attackrate and other_animrate go on the
        // player's stats; Conviction's resists and defense go on the foe (monster_auras).
        if (const auto* skill = now_ms < actor->boss_aura.until ? game_data->skills.get(actor->boss_aura.skill) : nullptr) {
            const d2d::rules::CalcEnv boss_env{ [](int) { return 0; }, [](int) { return 0; }, [](int) { return 0; }, actor->boss_aura.monster_level, nullptr };
            for (const auto& [id, value] : aura_values(*skill, boss_env, actor->boss_aura.level))
                if (id == kVelocityPercent || id == kAttackRate || id == kOtherAnimRate) st_sum[std::size_t(id)] += value;
        }
        for (const auto& aura : active_friendly) {
            auto entries = aura_values(*aura.skill, aura.env, aura.level);
            // FUN_005cf010 (0x5cf152..0x5cf1cc): when the player's own friendly aura has no
            // passivestate (Fanaticism) and mana > cost, passivestat1..5 is written onto the
            // caster's aurastate stat list via FUN_00627150 (overwriting any same aurastat,
            // e.g. Fanaticism's damagepercent = ln56 replaces party ln56/2).
            if ((aura.by_hero || aura.skill->id == actor->aura) && aura.skill->passive_state.empty()
                && actor->character.stats.values[kMana] > d2d::rules::mana_formula(*aura.skill, aura.level)) {
                for (std::size_t k = 0; k < aura.skill->passive_stat.size(); ++k) {
                    const int id = aura.skill->passive_stat[k];
                    if (id <= 0 || id == kLife || std::size_t(id) >= st_sum.size()) continue;
                    const int value = d2d::rules::eval_calc(game_data->skills, aura.skill->passive_calc[k], env, aura.skill->id, aura.level);
                    if (value == 0) continue;
                    const auto existing = std::ranges::find(entries, id, &std::pair<int, int>::first);
                    if (existing != entries.end()) existing->second = value;
                    else entries.emplace_back(id, value);
                }
            }
            for (const auto& [id, value] : entries)
                if (id != kLife && std::size_t(id) < st_sum.size()) st_sum[std::size_t(id)] += value;
        }
        // FUN_005cf3a0 (0x5cf46d..0x5cf4f5: Holy Fire, Holy Shock) and FUN_005d0920
        // (0x5d0a16..0x5d0a7b: Holy Freeze) put passivestat1..5 onto the caster's aurastate
        // list via FUN_0056b740 -> FUN_005cedc0 only while that aura is active (and mana >= cost);
        // a gear aura's pulse is the same do function (FUN_0056fe40 -> FUN_0056f7f0).
        for (const auto& [enemy_aura, enemy_lvl] : own_enemy) {
            if (!enemy_aura->passive_state.empty() || actor->character.stats.values[kMana] < d2d::rules::mana_formula(*enemy_aura, enemy_lvl)) continue;
            std::vector<std::pair<int, int>> entries;
            for (std::size_t k = 0; k < enemy_aura->passive_stat.size(); ++k) {
                const int id = enemy_aura->passive_stat[k];
                if (id <= 0 || id == kLife || std::size_t(id) >= st_sum.size()) continue;
                const int value = d2d::rules::eval_calc(game_data->skills, enemy_aura->passive_calc[k], env, enemy_aura->id, enemy_lvl);
                if (value == 0) continue;
                const auto existing = std::ranges::find(entries, id, &std::pair<int, int>::first);
                if (existing != entries.end()) existing->second = value;
                else entries.emplace_back(id, value);
            }
            for (const auto& [id, value] : entries) st_sum[std::size_t(id)] += value;
        }
        if (now_ms < actor->curses[0].until)                    // a monster's curse on the player
            for (const auto& [id, value] : curse_stats(actor->curses[0], env))
                if (id != kLife && std::size_t(id) < st_sum.size()) st_sum[std::size_t(id)] += value;
        if (now_ms < actor->stamina_pot.until) st_sum[d2d::d2s::kStaminaRecoveryBonus] += actor->stamina_pot.bonus;
        for (const auto& state : actor->potion_states)
            if (now_ms < state.until)
                for (const auto& [id, value] : state.stats) if (std::size_t(id) < st_sum.size()) st_sum[std::size_t(id)] += value;
        if (now_ms < actor->boost.until)
            for (const auto& [id, value] : actor->boost.stats) if (std::size_t(id) < st_sum.size()) st_sum[std::size_t(id)] += value;
        // Max life / mana % (item_maxhp_percent 76, item_maxmana_percent 77;
        // op 11 in FUN_00626200): the items' and Battle Orders' % summed, of
        // the raw maximum (own + the items' flat +life / +mana), not of the
        // attributes' op 8 share. Battle Orders' part raises life and mana
        // with it; the items' maxima follow what's worn, life and mana only
        // stay under them. The per-level maxima (216, 217, 242: op 2, in
        // 256ths) join the items' share, outside the % base as the op 8 share.
        {
            constexpr std::array<std::pair<int, int>, 3> kMax{ { { kMaxLife, kLife }, { kMaxMana, kMana }, { kMaxStamina, kStamina } } };
            constexpr std::array<std::size_t, 3> kBonus{ kMaxLife, kMaxMana, kMaxStamina };
            constexpr std::array<std::size_t, 2> kPercent{ kMaxLifePercent, kMaxManaPercent };
            std::array<std::int64_t*, 2> bo_share{ &actor->bo_life, &actor->bo_mana };
            for (std::size_t k = 0; k < 3; ++k) {
                auto& maximum = actor->character.stats.values[std::size_t(kMax[k].first)];
                auto& current = actor->character.stats.values[std::size_t(kMax[k].second)];
                std::int64_t want = actor->character.panel.bonus[kBonus[k]] * 256 + actor->character.panel.per_level_max[k];
                // 0x65ce40: those stats in 256ths.
                if (k < 2) {                              // Miriam: (409 + 466) mana +42% + 54 = the host's 1296
                    const std::int64_t raw = maximum - actor->item_max[k] - *bo_share[k] + actor->character.panel.max_flat[k] * 256;
                    const std::int64_t item_share = raw * actor->character.panel.max_percent[k] / 100;
                    const std::int64_t orders = raw * (actor->character.panel.max_percent[k] + st_sum[kPercent[k]]) / 100 - item_share;
                    maximum += orders - *bo_share[k];
                    // 0x56b6c0: cut as a state's stats go.
                    // 0x6275b0: cut to a lower maximum.
                    current = std::min(current + std::max<std::int64_t>(orders - *bo_share[k], 0), maximum);
                    *bo_share[k] = orders;
                    want += item_share;
                } else {
                    // Max stamina's op 1 entries (FUN_00626200 case 1): skill_staminapercent (162: Battle Orders',
                    // Vigor's, Werewolf's states) and skill_passive_staminapercent (163: Increased Stamina) each
                    // add the no-op sum (own + the items' flat) x it / 100 (d2d_rules_mul_div), a non-item's.
                    // The current stamina stays, under the new maximum.
                    std::array<std::int64_t, 2> pct{ st_sum[kSkillStaminaPercent], st_sum[kPassiveStaminaPercent] };
                    for (const auto& passive : passives)
                        if (passive.itype.empty() && (passive.stat == kSkillStaminaPercent || passive.stat == kPassiveStaminaPercent))
                            pct[passive.stat == kSkillStaminaPercent ? 0 : 1] += passive.value;
                    const std::int64_t raw = maximum - actor->item_max[k] - actor->stamina_share + actor->character.panel.max_flat[k] * 256;
                    std::int64_t share = 0;
                    if (raw != 0) for (const std::int64_t each : pct) share += raw * each / 100;
                    maximum += share - actor->stamina_share;
                    actor->stamina_share = share;
                }
                maximum += want - actor->item_max[k];
                current = std::min(current, maximum);
                actor->item_max[k] = want;
            }
        }
        actor->player_combat = player_fighter(&actor->pf_kick, &st_sum, &passives, &actor->psum);
        // Two weapons in a two-handed class's hands (FUN_006235a0): each alone, as FUN_00623c80 turns the
        // swinging one's stats on and the other's off when the mode starts (blow_fighter picks). When the
        // swinging one is the wielded weapon, the other is FUN_0063bf90's: of body cells 5 and 4 (weapons,
        // ItemTypes 0x2d) the one left when the other's id is the wielded id (inventory +0x1c); 0 when the
        // wielded id is -1 or neither's. Here each hand's fighter is built with the other's stats off.
        actor->two_hands = false;
        if (actor->character.character_class == 4 || actor->character.character_class == 6) {
            const auto weapon_in = [&](int slot) -> const d2d::d2s::Item* {
                const auto held = std::ranges::find_if(actor->character.items, [&](const d2d::d2s::Item& item) { return item.location == item_location::kEquipped && item.slot == slot; });
                if (held == actor->character.items.end() || !d2d::rules::item_usable(*held) || !game_data->rules.item_info.contains(held->code)
                    || game_data->rules.item_info.at(held->code).kind != 2) return nullptr;
                return &*held;
            };
            const auto *right = weapon_in(body_location::kRightArm), *left = weapon_in(body_location::kLeftArm);
            if (right && left) {
                actor->two_hands = true;
                actor->hand_combat[0] = player_fighter(nullptr, &st_sum, &passives, nullptr, right);
                actor->hand_combat[1] = player_fighter(nullptr, &st_sum, &passives, nullptr, left);
                // Its attack rate takes the two weapons' speeds averaged (rules::dual_wield_rate): stat 68 raw, as sias.
                const auto speed_of = [&](const d2d::d2s::Item& item) {
                    const auto base = game_data->rules.item_base.find(item.code);
                    return base == game_data->rules.item_base.end() ? 0 : base->second.speed;
                };
                actor->player_combat.sias += d2d::rules::dual_wield_rate(-speed_of(*right), -speed_of(*left));
            }
        }
        constexpr int kRes[4] = { kFireResist, kLightningResist, kColdResist, kPoisonResist };          // Fighter::res order: fire, lightning, cold, poison
        constexpr std::size_t kPanelRes[4] = { 0, 2, 1, 3 };  // PanelStats::res_cap order: fire, cold, lightning, poison
        // A resist aura's, shrine's, potion's or curse's on the total (Salvation, Resist Fire, an antidote, a
        // monster's Lower Resist), then the floor and the cap: 75 + every max resist (the stat after each), at
        // most 95 (FUN_0057be00 caps the total, so gear over the cap holds off a lowering).
        for (std::size_t k = 0; k < 4; ++k)
            if (const auto value = st_sum[std::size_t(kRes[k])], more = st_sum[std::size_t(kRes[k] + 1)]; value != 0 || more != 0) {
                actor->player_combat.res_max[k] = int(std::min<std::int64_t>(actor->character.panel.res_cap[kPanelRes[k]] + more, 95));
                d2d::rules::add_resist(actor->player_combat, k, int(value));
            }
        actor->player_combat.sias += int(st_sum[kAttackRate]);   // SIAS, raw (FUN_00623f50 adds stat 68 as it is)
        actor->other_rate = 100 + int(st_sum[kOtherAnimRate]) + chill_rate(now_ms) + slow_rate(now_ms);   // FUN_00460bf0's 100, the lists', chill's -50 (FUN_0057af80), a slow's
        actor->player_combat.velocity_pct += int(st_sum[kVelocityPercent]);
        // Each armor's and shield's own velocitypercent: minus its armor.txt speed (FUN_00557ab0, 0x557c18), on its wearer as
        // a weapon's attackrate is (tools/emu/item_speed.py).
        for (const auto& item : actor->character.items)
            if (item.location == item_location::kEquipped && gear_active(item)) actor->player_combat.velocity_pct -= armor_speed(*game_data, item);
        for (const auto& passive : passives) if (passive.stat == kVelocityPercent && passive.itype.empty()) actor->player_combat.velocity_pct += passive.value;   // Increased Speed
        // FUN_006223f0 (0x622425..0x622439) adds both skill_armor_percent (171) and unit item_armor_percent (16) from states.
        actor->defense_bare = actor->player_combat.defense;
        actor->armor_pct = st_sum[kSkillArmorPercent] + st_sum[kArmorPercent];
        actor->armor_override = st_sum[kArmorOverridePercent];
        actor->player_combat.defense = actor->defense();
        // The char panel shows the unit's full stats (FUN_004a7d00 reads them
        // through FUN_00625480): the states' resistances (to their cap, at
        // least -100) and defense, their attributes, Battle Orders' share of
        // the maxima for the blue; and each state's States.txt colours.
        auto& panel = actor->character.panel;
        for (std::size_t k = 0; k < 4; ++k) panel.res[kPanelRes[k]] = std::max(actor->player_combat.res[k], -100);
        panel.defense = actor->player_combat.defense;
        for (const std::size_t attribute : { kStr, kEne, kDex, kVit }) {
            panel.bonus[attribute] += st_sum[attribute];
            actor->attributes_not_gear[attribute] = st_sum[attribute];
            for (const auto& passive : passives)
                if (passive.itype.empty() && passive.stat == int(attribute)) actor->attributes_not_gear[attribute] += passive.value;
        }
        panel.bonus[kMaxLife] += actor->bo_life >> 8; panel.bonus[kMaxMana] += actor->bo_mana >> 8; panel.bonus[kMaxStamina] += actor->stamina_share >> 8;
        std::vector<std::string_view> active;
        for (const auto& state : states) if (const auto* skill = game_data->skills.get(state.skill)) active.push_back(skill->aurastate);
        for (const auto& aura : friendly_auras(actor->player.x, actor->player.y)) active.push_back(aura.skill->aurastate);
        if (const auto* curse = game_data->skills.get(actor->curses[0].skill); curse && now_ms < actor->curses[0].until) active.push_back(curse->auratarget);
        for (const auto& state : actor->potion_states) if (now_ms < state.until) active.push_back(state.state);
        for (const auto name : gear_states(*actor, false)) active.push_back(name);
        if (const int row = actor->boost.shrine; now_ms < actor->boost.until && row > 0 && std::size_t(row) < game_data->shrines.size())
            active.push_back(d2d::rules::shrine_state(game_data->shrines[std::size_t(row)].code));
        for (const auto name : active)
            if (const auto found = game_data->states.find(std::string(name)); found != game_data->states.end()) {
                panel.blue |= found->second.panel_blue;
                panel.red |= found->second.panel_red;
            }
        if (std::ranges::contains(active, std::string_view("holyshield"))) panel.blue |= d2d::rules::kPanelDefense;   // FUN_004a7d00: state 0x65 with a shield
        // Stats 0 / 2 whole: the save's own plus the gear's, the sets' and the states' (panel.bonus, above).
        d2d::rules::PanelUnit panel_unit{ .expansion = game_expansion, .str = int(actor->character.stats.get(kStr) + panel.bonus[kStr]),
                                          .dex = int(actor->character.stats.get(kDex) + panel.bonus[kDex]) };
        if (state_of("holyshield") && skill_level) panel_unit.holy_shield = skill_level(0x75);
        for (const int slot : { body_location::kRightArm, body_location::kLeftArm }) {     // FUN_0063c8f0: hand +0x10, then +0x14
            const auto held = std::ranges::find_if(actor->character.items, [&](const Item& item) { return item.location == item_location::kEquipped && item.slot == slot; });
            if (held == actor->character.items.end() || !d2d::rules::item_usable(*held)) continue;
            const auto info = game_data->rules.item_info.find(held->code);
            const auto base = game_data->rules.item_base.find(held->code);
            if (info == game_data->rules.item_info.end() || base == game_data->rules.item_base.end() || !d2d::rules::type_is(game_data->rules, info->second.type, "shld")) continue;
            panel_unit.shield = { true, base->second.min_1h, base->second.maxdam, base->second.str_bonus, base->second.dex_bonus };
            break;
        }
        // The thrown weapon: FUN_0063bef0's, when FUN_0062ba80 calls it throwable. Its mastery is the
        // best passive throw damage (346) whose type fits it; only Throwing Mastery gives one, and with it
        // the throwingmastery state FUN_004ea4a0 asks for.
        const auto type_of = [&](const Item& item) {
            const auto info = game_data->rules.item_info.find(item.code);
            return info == game_data->rules.item_info.end() ? std::string{} : info->second.type;
        };
        const auto thrown_of = [&](const Item* item) {
            d2d::rules::PanelUnit::Thrown thrown;
            if (!item || !throwable(*game_data, item->code)) return thrown;
            const auto base = game_data->rules.item_base.find(item->code);
            if (base == game_data->rules.item_base.end()) return thrown;   // throwable() found it; kept for the reader
            const std::string type = type_of(*item);
            thrown = { .held = true, .potion = d2d::rules::type_is(game_data->rules, type, "tpot"),
                       .str_bonus = base->second.str_bonus, .dex_bonus = base->second.dex_bonus };
            for (const auto& passive : passives) {
                if (!d2d::rules::type_is(game_data->rules, type, passive.itype)) continue;
                if (passive.stat == kPassiveMasteryThrowDamage) thrown.mastery = std::max(thrown.mastery, passive.value);
                if (passive.stat == kPassiveMasteryThrowToHit) thrown.tohit = std::max(thrown.tohit, passive.value);
            }
            return thrown;
        };
        const auto* wielded = d2d::rules::wielded_weapon(game_data->rules, actor->character.items);
        panel_unit.thrown = thrown_of(wielded);
        panel_unit.armed = wielded != nullptr;
        // Two hands (FUN_004e93a0): a Barbarian or an Assassin (FUN_006235a0) with a usable item that is
        // no throwing potion in each; then the wielded weapon alone and, when the other hand's is a usable
        // weapon too (FUN_004e9260: the hand that isn't the wielded one's), that one alone.
        // The panel's own fighter: the melee masteries even after a throw (player_fighter's `melee`); a
        // throw's line takes the throw mastery itself (PanelUnit::Thrown). Its stats are the same frame's.
        d2d::rules::Fighter panel_kick;
        auto panel_fighter = player_fighter(&panel_kick, &st_sum, &passives, nullptr, nullptr, true);
        actor->attack_ar_pct = panel_fighter.ar_pct;
        panel_fighter.ar_base_bare = actor->player_combat.ar_base_bare;
        panel_unit.kick = &panel_kick;
        panel_unit.progressive_tohit = progressive_tohit();
        for (const auto& held : actor->charges)
            if (held.count > 0) panel_unit.charges.push_back({ held.skill, held.level, held.count });   // stat 0x15f: the level it was put on at
        d2d::rules::Fighter main_fighter, off_fighter;
        panel_unit.dual_class = actor->character.character_class == 4 || actor->character.character_class == 6;
        if (panel_unit.dual_class) {
            const auto hand_item = [&](int slot) -> const Item* {
                const auto held = std::ranges::find_if(actor->character.items, [&](const Item& item) { return item.location == item_location::kEquipped && item.slot == slot; });
                if (held == actor->character.items.end() || !d2d::rules::item_usable(*held) || d2d::rules::type_is(game_data->rules, type_of(*held), "tpot")) return nullptr;
                return &*held;
            };
            const Item *right = hand_item(body_location::kRightArm), *left = hand_item(body_location::kLeftArm);
            panel_unit.both_hands = right && left;
            if (panel_unit.both_hands && wielded) {
                // The wielded weapon's body location (FUN_00627d40, item data +0x44) picks the other hand.
                const Item* other = wielded->slot == body_location::kRightArm ? left : right;
                const bool two = other != wielded && d2d::rules::type_is(game_data->rules, type_of(*other), "weap") && d2d::rules::item_usable(*wielded);
                main_fighter = two ? player_fighter(nullptr, &st_sum, &passives, nullptr, wielded, true) : panel_fighter;
                panel_unit.main_hand = { &main_fighter, thrown_of(wielded) };
                if (two) {
                    off_fighter = player_fighter(nullptr, &st_sum, &passives, nullptr, other, true);
                    panel_unit.off_hand = { &off_fighter, thrown_of(other) };
                }
            }
        }
        panel.block = actor->player_combat.block > 0 ? actor->player_combat.block : actor->player_combat.weapon_block;   // FUN_00622720, else FUN_004a70c0: the defence hover's
        const auto panel_env = skill_text::with_missiles(*game_data, env);   // FUN_00646d00: SkillDesc calcs with their missiles' operands
        const std::uint32_t chosen[2] = { actor->character.header.left_skill, actor->character.header.right_skill };
        for (std::size_t k = 0; k < 2; ++k) {
            if (const auto* skill = game_data->skills.get(int(chosen[k]))) {
                panel_unit.concentration = concentration_share(actor->player.x, actor->player.y, skill->par[0]);
                panel.attack[k] = d2d::rules::attack_line(game_data->skills, *skill, panel_env, skill_level ? skill_level(skill->id) : 1,
                                                          panel_fighter, panel_fighter.mastery_tohit, panel.blue, panel.red,
                                                          skill_status(skill->id, now_ms), panel_unit);   // FUN_004d9fc0: 0, 1, 6, 8 draw
            }
        }
        pets_recap(now_ms);
    }

// The player's pet caps (FUN_00575900): each pet type a node of the player's
// skill list names takes the highest petmax (at least 1) of those nodes at
// their levels (FUN_00646ca0); a type none names takes its PetType basemax
// (0 for every summon type, 1 for single and hireable). FUN_00575850 cuts
// the type's list to it, the first (oldest, FUN_005747b0) going first
// (FUN_005750e0); the hireling's row (7) is never cut, and row 1 (single)
// takes no cap but 1. The list's nodes are the skills themselves and an
// entry per active item's charged skill with charges left: the stat hook
// (0x55b800, stat 0xcc) adds it and takes it off at 0 charges or with the
// item (FUN_00647320's last argument), so a Valkyrie from charges is cut
// once its entry goes (a weapon swap, the last charge). game.exe runs it as
// the skills change (a skill point, a state's expiry, FUN_0056bd90's gear
// and passives pass, that hook); a cap depends on the list alone, so once
// a frame gives the same pets. tools/emu has no oracle for it: Redivivus's
// byte-matched source (PlayerPets.cpp, MATCH at 0x575900) read.
// 0x56de40, 0x583bd0: after the passives.
// 0x575a80: each type's basemax.
auto Fight::pets_recap(std::uint32_t now_ms) -> void {
        if (actor->pets.empty() || !skill_level) return;
        // A cast from a charge reads its entry's level through skill_level: the skill's own node is asked with that
        // entry set aside (its own node is in charged_skills).
        std::vector<std::pair<int, int>> nodes;                          // skill id, level
        {
            const ChargedSkill casting = std::exchange(actor->item_charge, ChargedSkill{});
            for (const auto& row : game_data->skills.rows)
                if (!row.pettype.empty())
                    if (const int lvl = skill_level(row.id); lvl > 0) nodes.emplace_back(row.id, lvl);
            actor->item_charge = casting;
        }
        for (const auto& entry : charged_skills(actor->character.items)) nodes.emplace_back(entry.skill, entry.level);
        std::vector<std::pair<std::string, int>> caps;
        const auto env = calc_env();
        for (const auto& pet : actor->pets) {
            const auto* summoned_by = game_data->skills.get(pet.skill);
            if (!summoned_by || summoned_by->pettype.empty() || summoned_by->pettype == "none" || summoned_by->pettype == "hireable"
                || std::ranges::contains(caps, summoned_by->pettype, &std::pair<std::string, int>::first)) continue;
            int cap = 0;
            for (const auto& [id, lvl] : nodes)
                if (const auto* row = game_data->skills.get(id); row && row->pettype == summoned_by->pettype)
                    cap = std::max(cap, std::max(d2d::rules::eval_calc(game_data->skills, row->petmax, env, id, lvl), 1));
            if (cap < 1)
                if (const auto* pet_type = game_data->pet_type(summoned_by->pettype)) cap = pet_type->base_max;
            if (summoned_by->pettype == "single" && cap != 1) continue;
            caps.emplace_back(summoned_by->pettype, cap);
        }
        std::vector<std::string_view> types;
        types.reserve(actor->pets.size());
        for (const auto& pet : actor->pets) {
            const auto* row = pet.unlisted || pet.monster.mode == "DT" ? nullptr : game_data->skills.get(pet.skill);   // a dead one is off its list
            types.emplace_back(row ? std::string_view(row->pettype) : std::string_view{});
        }
        std::vector<std::pair<std::string_view, int>> capped;
        capped.reserve(caps.size());
        for (const auto& [type, cap] : caps) capped.emplace_back(type, cap);
        const auto cut = d2d::rules::pets_over_caps(types, capped);
        for (const auto index : cut) drop_pet(actor->pets[index], now_ms);
    }

// The unit's stats are live in game.exe: a command that moves gear changes them before the next command
// reads them (FUN_00644920's at a skill point), where update_fighters runs once a frame.
auto Fight::attribute_totals() const -> std::array<int, 4> {
        const auto gear = panel_stats(*game_data, actor->character.header, actor->character.items, actor->character.stats).bonus;
        std::array<int, 4> totals{};
        for (std::size_t stat = 0; stat < totals.size(); ++stat)
            totals[stat] = int(actor->character.stats.get(int(stat)) + gear[stat] + actor->attributes_not_gear[stat]);
        return totals;
    }

auto Fight::calc_env() -> d2d::rules::CalcEnv {
        d2d::rules::CalcEnv env{ skill_base, skill_level, [this](int id) { return id >= 0 && std::size_t(id) < actor->psum.size() ? int(actor->psum[std::size_t(id)]) : 0; },
                                 int(actor->character.stats.get(d2d::d2s::kLevel)), &rng };
        env.base_stat = [this](int id) { return int(own_stat(id)); };
        env.attack_rating = [this] { return actor->player_combat.attack_rating; };
        return env;
    }

auto Fight::friendly_auras(float x, float y, const Monster* taker) const -> std::vector<AuraOn> { return auras_at(x, y, false, taker); }

// Do 65 (FUN_005cf010) puts aurastate (+0x80) on the caster (FUN_0056b740 ->
// FUN_005cedc0) and auratargetstate (+0x82) on each ally in range its
// aurafilter takes (FUN_0056b7e0); do 66 / 81 put aurastate on the caster
// too. A state's overlays are its look, so the merc in the player's Might
// shows Might's glyph, and the player in the merc's or a totem's shows
// theirs. The own aura's state, whatever its kind, then each friendly
// aura's target state (aurastate when it has none), one of each name.
// In 1.14d every Paladin aura's two states are one; a totem's differ
// (oaksagecontrol on the totem, oaksage on its allies).
// A pet (`taker`) takes a friendly aura only past its aurafilter as an ally (FUN_0056b3e0's 0x10000 with
// FUN_00554de0: Might's 0x12003 takes a summon, an npc row's never).
auto Fight::aura_states_on(float x, float y, int own_aura, const Monster* taker) const -> std::vector<std::string_view> {
        return aura_states_of(own_aura, friendly_auras(x, y, taker));
    }

auto Fight::aura_states_of(int own_aura, const std::vector<AuraOn>& auras) const -> std::vector<std::string_view> {
        std::vector<std::string_view> out;
        const auto add = [&](std::string_view state) { if (!state.empty() && !std::ranges::contains(out, state)) out.push_back(state); };
        if (const auto* own = own_aura > 0 ? game_data->skills.get(own_aura) : nullptr) add(own->aurastate);
        for (const auto& aura : auras)
            if (aura.skill->id != own_aura) add(!aura.skill->auratarget.empty() ? aura.skill->auratarget : aura.skill->aurastate);
        return out;
    }
// The enemy auras (do 66, Holy Freeze's 81) over the monster the same
// way: the player's and the merc's (an Act 2 merc's Holy Freeze), each
// only when its aurafilter takes the monster from its holder's spot
// (FUN_0056b7e0 runs the aura's callback, its state and aurastats, only
// on a unit FUN_0056b3e0 takes): none behind a wall for 0x200, none in
// town, Holy Freeze's slow not on a prime evil.
auto Fight::enemy_auras(const Monster& monster) const -> std::vector<AuraOn> { return auras_at(monster.unit.x, monster.unit.y, true, &monster); }

auto Fight::auras_at(float x, float y, bool enemy, const Monster* taker) const -> std::vector<AuraOn> {
        return auras_of(*actor, x, y, enemy, [&](const d2d::rules::Skill& skill, const Monster* holder, float from_x, float from_y) {
            if (!enemy && holder == taker) return true;   // its caster's own (FUN_0056b740): no filter, in a town too
            // ponytail: the merc's own stats take an ally's aura outside a town with no aurafilter asked; its look asks it (World::view).
            const bool by_merc = !enemy && actor->merc && taker == &*actor->merc;
            if (taker && !by_merc) return aura_takes(skill, *taker, from_x, from_y, enemy ? taker->align == 2 : true);   // a friendly one on a pet: as an ally; an enemy query skips a converted monster
            return enemy || !in_town(level) || player_takes(skill.aura_filter, x, y, false, true, from_x, from_y);   // in a town none on an ally (0x2000)
        });
    }

// Another hero's auras go at its own levels (hero_level: its +skills, shrine and self states) and calc env.
auto Fight::auras_of(const Hero& from, float x, float y, bool enemy, const AuraFilter& takes) const -> std::vector<AuraOn> {
        using namespace d2d::d2s;
        std::vector<AuraOn> out;
        const bool acting = &from == actor;
        const std::function<int(int)> base = acting ? skill_base : std::function<int(int)>([this, &from](int id) { return skill_base_level(*game_data, from.character, id); });
        const std::function<int(int)> levels = acting ? skill_level
                                                      : std::function<int(int)>([this, &from](int id) { return hero_level ? hero_level(from, id) : skill_base_level(*game_data, from.character, id); });
        const auto add = [&](int skill_id, int lvl, d2d::rules::CalcEnv&& env, const Monster* holder, float from_x, float from_y) {
            const auto* skill = game_data->skills.get(skill_id);
            const bool kind = enemy ? skill && skill->aura && (skill->srvdofunc == ServerDoFunction::kEnemyAura || skill->srvdofunc == ServerDoFunction::kHolyFreeze)
                                    : skill && skill->srvdofunc == ServerDoFunction::kFriendlyAura;
            if (!kind || lvl < 1) return;
            const int radius = d2d::rules::eval_calc(game_data->skills, skill->aurarange, env, skill->id, lvl);
            const int target_x = int(std::floor(x * 5)), target_y = int(std::floor(y * 5));
            const int origin_x = int(std::floor(from_x * 5)), origin_y = int(std::floor(from_y * 5));
            // A friendly one's walk is do 65's FUN_0056b7e0 (0x5cf224, from the caster's own subtile) as an enemy one's:
            // whole subtiles, the place inside one no part (tools/emu/friendly_aura_reach.py).
            // A radius of 0 or less reaches no other unit (the walk returns at 0x56b80d); a friendly one's caster still has its own.
            if (radius <= 0 ? (enemy || target_x != origin_x || target_y != origin_y) : !d2d::rules::area_reach(target_x - origin_x, target_y - origin_y, radius)) return;
            if (!takes(*skill, holder, from_x, from_y)) return;
            out.push_back({ skill, lvl, std::move(env), holder == nullptr });
        };
        const auto no_skills = [](int) { return 0; };
        const auto hero_env = [&]() -> d2d::rules::CalcEnv {
            return { base, levels, [&from](int id) { return id >= 0 && std::size_t(id) < from.psum.size() ? int(from.psum[std::size_t(id)]) : 0; }, int(from.character.stats.get(kLevel)), nullptr };
        };
        add(from.aura, levels ? levels(from.aura) : 1, hero_env(), nullptr, from.player.x, from.player.y);
        // Its gear's (stat 151, gear_auras_worn) at the stat's level, once cast and while their pulses run
        // (FUN_005bf510 casts only an `immediate` row; another's state comes with its first pulse, FUN_0056fe40):
        // the player's from the player, the merc's from the merc in the merc's env.
        const bool merc_here = from.merc && from.merc->alive() && from.merc->mode != "DT";
        for (const auto& worn : from.gear_auras) {
            if (!worn.on()) continue;
            if (!worn.merc) add(worn.skill, worn.level, hero_env(), nullptr, from.player.x, from.player.y);
            else if (merc_here) add(worn.skill, worn.level, { no_skills, no_skills, no_skills, from.merc_st.level, nullptr }, &*from.merc, from.merc->unit.x, from.merc->unit.y);
        }
        // The merc's (its AI's pick, merc_turn), at its level for that skill (mercs have no synergies).
        if (merc_here)
            for (std::size_t k = 0; k < from.merc_ids.size(); ++k)
                if (from.merc_ids[k] == from.merc_aura && from.merc_aura > 0)
                    add(from.merc_aura, from.merc_levels[k], { no_skills, no_skills, no_skills, from.merc_st.level, nullptr }, &*from.merc, from.merc->unit.x, from.merc->unit.y);
        // A totem's (Oak Sage, Heart of Wolverine, Spirit of Barbs).
        for (const auto& pet : from.pets)
            if (pet.monster.alive() && pet.where == level)
                add(pet.aura, pet.aura_level, { base, levels, no_skills, int(from.character.stats.get(kLevel)), nullptr }, &pet.monster, pet.monster.unit.x, pet.monster.unit.y);
        // FUN_005cedc0 puts an aura's state through FUN_0056e970 (do 65 on allies; do 66's FUN_005cf2a0, 0x5cf349, and Holy
        // Freeze's FUN_005d07c0, 0x5d0885, on enemies): a unit holds one list per state, a second source failing under a
        // higher stored level and only extending an equal one. So of two sources of one aura (the player's and the merc's
        // Holy Freeze) one's stats count, the higher level's; each caster's pulse still hits (aura_pulse).
        // At an equal level game.exe keeps the first list but each pulse rewrites its stats (FUN_00627150, 0x5cef1e); here the first
        // listed (the player's). The two can differ only by a caster-dependent value at one level, and none of the Act 2
        // mercs' auras (Hireling.txt: Prayer, Defiance, Blessed Aim, Thorns, Holy Freeze, Might) has one: their aurastats
        // are ln34 / dm34 and Prayer's edns with no EDmgSymPerCalc, its level's alone.
        std::vector<AuraOn> one_each;
        const auto state = [](const AuraOn& aura) -> const std::string& { return !aura.skill->auratarget.empty() ? aura.skill->auratarget : aura.skill->aurastate; };
        for (auto& aura : out) {
            const auto held = std::ranges::find_if(one_each, [&](const AuraOn& other) { return state(other) == state(aura); });
            if (held == one_each.end()) one_each.push_back(std::move(aura));
            else if (aura.level > held->level) *held = std::move(aura);
        }
        return one_each;
    }

auto Fight::merc_calc_env() -> d2d::rules::CalcEnv {
        return { [](int) { return 0; }, [](int) { return 0; }, [](int) { return 0; }, actor->merc_st.level, &rng };
    }

auto Fight::need_mana(std::uint32_t now_ms) -> void {
        static constexpr std::array<const char*, 7> kNeedMana{ "amazon_needmana_1", "sorceress_needmana_1", "necromancer_needmana_1",
            "paladin_needmana_1", "barbarian_needmana_1", "druid_needmana_1", "assassin_needmana_1" };
        class_voice(kNeedMana[std::size_t(std::clamp(actor->character.character_class, 0, 6))], now_ms);
    }

auto Fight::class_voice(std::string_view name, std::uint32_t now_ms) -> void {
        cues.cue_on(unit_key(kSoundOnPlayer, actor->id), name, now_ms, actor->player.x, actor->player.y, Cues::kClassLine);
    }

auto Fight::impossible(std::uint32_t now_ms) -> void {
        static constexpr std::array<const char*, 7> kImpossible{ "amazon_impossible_1", "sorceress_impossible_1", "necromancer_impossible_1",
            "paladin_impossible_1", "barbarian_impossible_1", "druid_impossible_1", "assassin_impossible_1" };
        class_voice(kImpossible[std::size_t(std::clamp(actor->character.character_class, 0, 6))], now_ms);
    }

// The client starts a player's skill at a unit through FaceTarget (FUN_004c6eb0 -> FUN_00465bf0 with
// EDX 0, 0x4c6ee5) and at a point through FUN_00621c00 (FUN_004c6f40), both from the player's command
// handler (FUN_00461250); a click on a player or an object aims the same way (FUN_00480930). Each ends
// in FUN_00649ef0(path, x, y, 0): FUN_006485f0 sets only the goal and step, and FUN_00463390 turns it a
// step each frame in every mode (FUN_00648640). Of FUN_006488a0's direct callers (the facing set at
// once; a scan for call rel32) none is a player's action. A moving skill faces its way at once each frame (face: now and goal), so no turn carries over it.
auto Fight::turn_toward(float x, float y) -> void {
        auto& unit = actor->player;
        if (missile_direction(unit.facing.now, 16) != unit.dir) face(unit, unit.dir);
        turn_to(unit, int(std::floor(x * 5)), int(std::floor(y * 5)));
        unit.turns_on = true;
    }

// A swing starts: the skill in use when it's built, paid for from mana
// (FUN_0056c160's cost); short of mana, a skill with AttackNoMana
// swings a plain attack instead, any other doesn't swing. The host's
// swing in a joined game (shown) is for show: not asked.

// Its animation (A1, KK for the kicks) at the swing's speed; Dragon
// Talon's kick count is calc1 (FUN_005d5970).
auto Fight::start_swing(std::uint32_t now_ms, bool shown) -> bool {
        actor->direct_swing = false;
        actor->swing_skill = 0;
        actor->kicks_left = 0;
        actor->item_charge = actor->attack_charge;            // the queued attack's entry (World::apply), if any
        const auto* skill = game_data->skills.get(actor->attack_skill);
        if (skill && actor->attack_skill != 0) {
            // The walk's end asks again (FUN_00461250 commands 0x15 / 0x16 -> FUN_00461180 -> FUN_004610c0).
            const int asked = shown ? actor->attack_skill : ask(actor->attack_skill, now_ms);
            if (asked < 0) { actor->attack_mon = actor->attack_player = -1; return false; }
            if (!skill_built(*skill)) {
                if (std::ranges::find(told, actor->attack_skill) == told.end()) {
                    told.push_back(actor->attack_skill);
                    d2d::log::info("not implemented: skill {} (srvstfunc {}, srvdofunc {}) - a plain attack for now",
                                   skill->name, int(skill->srvstfunc), int(skill->srvdofunc));
                }
            } else if (asked == actor->attack_skill) {
                const int lvl = cast_level(asked);
                const auto started = shown ? MoveStart::kMove : move_start(*skill);
                if (started == MoveStart::kRefused) { actor->attack_mon = actor->attack_player = -1; return false; }
                pay(*skill, lvl);
                if (started == MoveStart::kMove) actor->swing_skill = actor->attack_skill;
                // 0x4f20c0: the client's Dragon Talon.
                if (skill->srvstfunc == ServerStartFunction::kDragonTalon || skill->srvstfunc == ServerStartFunction::kRepeatedHit || skill->srvstfunc == ServerStartFunction::kFend) {   // Talon's kicks (FUN_005d5970), Zeal's hits (FUN_005daf40)
                    const auto env = calc_env();
                    // 0x4f4450: the client's Zeal and Fury.
                    int value = d2d::rules::eval_calc(game_data->skills, skill->calc[0], env, skill->id, lvl);
                    // 0x4f42e0: the client's.
                    // Fend (FUN_005dae30): one per enemy in reach (FUN_0056bc80), at most calc1.
                    // ponytail: game.exe counts hostile players too. Its hits then ring monsters and players by unit id
                    // (FUN_0056bd10); d2d's players have no game unit id to order among the monsters', so repeat_hit goes
                    // round monsters only, and counting players here would hit one target twice.
                    if (skill->srvstfunc == ServerStartFunction::kFend) value = std::min(value, int(in_reach().size()));
                    actor->kicks_left = std::max(value, 1) - 1;
                }
            }
        }
        if (!shown && actor->swing_skill == 0 && potion_wielded()) { actor->attack_mon = actor->attack_player = -1; return false; }
        const auto* used = game_data->skills.get(actor->swing_skill);
        set_pmode(swing_mode(), now_ms);
        start_sequence(now_ms);
        // A start-32 (FUN_005d7ea0: do-2 Bash family, do-79 Conversion) or start-29 (FUN_005ce790: do-64 Sacrifice)
        // skill builds its blow now (FUN_0057dbf0 -> FUN_0057ca80) and keeps it for its do (FUN_0056f1f0 /
        // FUN_005d0350 / FUN_005ce8e0). FUN_005ce790 checks melee reach at start (FUN_00622c40 extra 0, 0x5ce7ec)
        // and stores no record when out of reach; FUN_005d7ea0 stores a miss with no roll when the monster is no
        // foe (FUN_00554200) or out of reach (FUN_0057ec10 returns 0 before its to-hit draw); before the self state.
        // Dragon Talon's first kick (FUN_005d5970) as Sacrifice's: in reach or none, nor any after it.
        // Feral Rage and Maul (start 56, FUN_005c7690, do 120): the whole record at the start as the Bash family's, a miss too.
        if (used && actor->swing_skill != 0
            && (used->srvdofunc == ServerDoFunction::kResolveHit || used->srvdofunc == ServerDoFunction::kConversion || used->srvdofunc == ServerDoFunction::kStackingStrike
                || used->srvdofunc == ServerDoFunction::kSacrifice || used->srvdofunc == ServerDoFunction::kDragonTalon)
            && !shown && actor->attack_mon >= 0 && std::size_t(actor->attack_mon) < monsters.size()) {
            const auto struck = std::size_t(actor->attack_mon);
            const auto& target = monsters[struck];
            const bool asks_reach = used->srvdofunc == ServerDoFunction::kSacrifice || used->srvdofunc == ServerDoFunction::kDragonTalon;
            if (asks_reach && !melee_reach_to(target, false, false)) actor->kicks_left = 0;
            else {
                const bool foe = target.targetable() && target.align != 2 && melee_reach_to(target, true);
                auto built = foe ? build_blow(struck, true) : Hero::BuiltBlow{};
                const bool hits = built.blow.hit;
                actor->hit_records.add(player_key(), { 1, target.id }, std::move(built));
                if (hits && used->srvstfunc == ServerStartFunction::kImpale) impale_wear(*used, now_ms);
            }
        } else if (used && actor->swing_skill != 0
                   && (used->srvdofunc == ServerDoFunction::kResolveHit || used->srvdofunc == ServerDoFunction::kConversion || used->srvdofunc == ServerDoFunction::kStackingStrike
                       || used->srvdofunc == ServerDoFunction::kSacrifice || used->srvdofunc == ServerDoFunction::kDragonTalon)
                   && !shown && actor->attack_mon < 0 && actor->attack_player >= 0) {
            // At a hostile player the same, its record keyed by unit type 0 (FUN_0057dbf0 takes the target's type and id).
            if (Hero* struck = hero_of(actor->attack_player); struck && ((used->srvdofunc != ServerDoFunction::kSacrifice && used->srvdofunc != ServerDoFunction::kDragonTalon) || melee_reach_to(*struck, false))) {
                const bool foe = may_strike(*struck) && melee_reach_to(*struck, true);
                auto built = foe ? build_blow(player_struck(*struck), struck->seed, d2d::rules::knockback_calc(true, false, false), true) : Hero::BuiltBlow{};
                const bool hits = built.blow.hit;
                actor->hit_records.add(player_key(), { 0, struck->id }, std::move(built));
                if (hits && used->srvstfunc == ServerStartFunction::kImpale) impale_wear(*used, now_ms);
            }
        }
        if (used && actor->swing_skill != 0 && used->srvdofunc == ServerDoFunction::kResolveHit && used->aurastat[0] >= 0) self_state(*used, now_ms);
        actor->pstruck = false;
        return true;
    }

// An SQ skill plays its sequence (FUN_00663310: seqnum's frames for
// the weapon class) at the attack's speed; with no frames for the
// weapon it swings once. Its AnimData record is mode 0x12's, whose COF
// name takes the override table's "gh" (0x745900: modes 0x12 and 0x13,
// FUN_0064f5b0; compcode.md): the class's GH record for the weapon
// class, through attack_ticks, 30 points slower for a UseAttackRate
// skill (rules::sequence_sias).
// Its seqinput is the frame a new command may cut it from (sequence_open, press_open).
// A run that loops (start_move: Whirlwind, Charge) keeps pmode_until ~0: it ends where its do ends it
// (Whirlwind at its point, FUN_005d9580; Charge by FUN_005cf900), not after one pass of the frames.
auto Fight::start_sequence(std::uint32_t now_ms) -> void {
        actor->seq = {};
        actor->seq_struck = 0;
        actor->seq_sounded = 0;
        actor->seq = skill_sequence();
        if (actor->seq.empty()) return;
        const auto& attack_anim = player_anim(kModeGH);
        start_move(*game_data->skills.get(actor->swing_skill), now_ms);
        const auto* skill = game_data->skills.get(actor->swing_skill);   // skill_sequence() found it: a sequence skill's row
        const int sias = actor->player_combat.sias + chill_rate(now_ms) + slow_rate(now_ms) + d2d::rules::sequence_sias(skill->use_attack_rate, skill->seqtrans);
        const auto ticks = d2d::rules::attack_ticks(int(actor->seq.size()), int(attack_anim.speed ? attack_anim.speed : 256), actor->player_combat.ias, actor->player_combat.wsm, sias);
        actor->seq_speed = d2d::rules::attack_speed(int(attack_anim.speed ? attack_anim.speed : 256), actor->player_combat.ias, actor->player_combat.wsm, sias);
        if (!actor->seq_loop) actor->pmode_until = now_ms + std::uint32_t(ticks) * 40;
        actor->seq_frame_ms = std::max<std::uint32_t>(std::uint32_t(ticks) * 40 / std::uint32_t(actor->seq.size()), 1);
        actor->prate = 1.f;
    }

auto Fight::skill_sequence() const -> std::span<const d2d::rules::SeqFrame> {
        const auto* skill = game_data->skills.get(actor->swing_skill);
        if (!skill || actor->swing_skill == 0 || skill->anim != "SQ" || skill->seqnum <= 0) return {};
        const auto& attack_anim = player_anim(kModeA1);
        std::string weapon_class = attack_anim.name.size() >= 7 ? attack_anim.name.substr(4) : "hth";
        for (auto& letter : weapon_class) letter = char(std::tolower((unsigned char)letter));
        return d2d::rules::sequence(skill->seqnum, weapon_class);
    }

// Attack's start (FUN_004c5f30; the server's do FUN_0056f070 gives 0 for the same): none with a throwing potion for a weapon.
auto Fight::potion_wielded() const -> bool {
        const auto* weapon = d2d::rules::wielded_weapon(game_data->rules, actor->character.items);
        return weapon && throwing_potion(*game_data, weapon->code);
    }

// The movement a moving skill starts with (its srvstfunc):
// Whirlwind (FUN_005d8f50) at the class's walk velocity (FUN_0056e5b0:
// CharStats +0x40) along a type 7 path to the point found with mask
// 0xc01 (FUN_00648ce0: walls, no units) and walked with 0x401 to its
// last point, its sequence over and over; no path, no whirl (FUN_00571b70);
// Charge (FUN_005cf6b0) at the monster at run velocity × (max(velocity
// percent, 50) + par1) / 100 (velocitypercent: 100 + Fighter::velocity_pct,
// FUN_00620e80's run bonus, chill's -50, Burst of Speed, Holy Freeze's
// slow, ...); Leap Attack (FUN_005da540) waits for its takeoff event.
auto Fight::whirl_route() const -> std::vector<std::pair<float, float>> {
        UnitState walker = actor->player;
        walker.shape.mask = 0xc01;
        return player_walk(*level, actor->player.x, actor->player.y, actor->move_x, actor->move_y, false, Crowd{}, &walker, nullptr);
    }

auto Fight::hold_landing(std::pair<int, int> spot) -> void {
        actor->landing_mark = landing_stamp((float(spot.first) + 0.5f) / 5, (float(spot.second) + 0.5f) / 5, actor->player.shape.mask);
        actor->landing_held = true;
    }

// Whirlwind (FUN_005d8f50, the client's FUN_004c9120): a target in melee reach takes a plain attack (FUN_0056e230), the cost
// paid all the same; no path refuses it. Leap Attack (FUN_005da540) at a unit: no landing (FUN_00645ca0) is a plain
// attack in reach, else refused; found, it's held till it lands.
// 0x4c7630: the client's: a plain attack at a unit in reach.
// 0x4c8d90: the client's Leap Attack start, the spot held as its landing.
auto Fight::move_start(const d2d::rules::Skill& skill) -> MoveStart {
        if (skill.srvstfunc == ServerStartFunction::kRabies) return rabies_starts(skill) ? MoveStart::kMove : MoveStart::kRefused;
        const bool whirl = skill.srvstfunc == ServerStartFunction::kWhirlwind;
        if (!whirl && skill.srvstfunc != ServerStartFunction::kLeapAttack) return MoveStart::kMove;
        const bool at_monster = actor->attack_mon >= 0 && std::size_t(actor->attack_mon) < monsters.size();
        const Hero* struck = at_monster ? nullptr : hero_of(actor->attack_player);
        const bool in_reach = at_monster ? melee_reach_to(monsters[std::size_t(actor->attack_mon)], false, false) : struck && melee_reach_to(*struck, false);
        if (in_reach) return MoveStart::kPlainAttack;
        if (whirl) return whirl_route().empty() ? MoveStart::kRefused : MoveStart::kMove;
        const auto* target = at_monster ? &monsters[std::size_t(actor->attack_mon)].unit : struck ? &struck->player : nullptr;
        if (!target) return MoveStart::kMove;                     // direct input's own point
        if (in_town(level)) return MoveStart::kRefused;
        Crowd around;
        crowd_around(around, actor->player.x, actor->player.y);
        const auto spot = leap_attack_spot(*level, around, actor->player, target->x.subtile(), target->y.subtile());
        if (!spot) return MoveStart::kRefused;
        hold_landing(*spot);
        return MoveStart::kMove;
    }

auto Fight::start_move(const d2d::rules::Skill& skill, std::uint32_t now_ms) -> void {
        actor->smove = {};
        actor->seq_loop = 0;
        actor->whirl_next = 0;
        actor->charge_next_do = 0;
        actor->whirl_begun = actor->whirl_left = false;          // FUN_005d8f50: flags 1, +0x24 0
        const auto cls = std::size_t(std::max(actor->character.character_class, 0));
        if (skill.srvdofunc == ServerDoFunction::kWhirlwind) {
            auto route = whirl_route();
            const auto end = route.empty() ? std::pair{ float(actor->player.x), float(actor->player.y) } : route.back();
            actor->smove = { end.first, end.second, cells_per_sec(float(game_data->walk_velocity[cls])), true, false, std::move(route) };
            actor->seq_loop = d2d::rules::kWhirlLoop;
            if (!actor->smove.route.empty()) hold_landing({ int(std::floor(end.first * 5)), int(std::floor(end.second * 5)) });   // FUN_005d8f50, its path's last subtile
            actor->pmode_until = ~0u;
            actor->whirl_next = now_ms;
        } else if (skill.srvdofunc == ServerDoFunction::kCharge) {
            // FUN_005cf6b0 (0x5cf833..0x5cf864): the 8.8 MulDiv after
            // FUN_00620e80's run bonus and the chill state's -50.
            const int velocity = d2d::rules::charge_velocity(game_data->walk_velocity[cls], game_data->run_velocity[cls], actor->player_combat.velocity_pct,
                                                             now_ms < actor->chilled, skill.par[0]);
            // Its path (FUN_00649970) keeps the player's own collision mask, 0x1c09 with the units' 0x1000: unlike
            // Whirlwind's FUN_00648ce0(path, 0x401), FUN_005cf6b0 only sets its steps and velocity (FUN_00648e70,
            // FUN_00649050, FUN_00648690). So it goes round the units in the way, up to its target (whose stamp,
            // as the target's, isn't in the way: player_walk).
            Crowd around;
            crowd_around(around, actor->player.x, actor->player.y);
            if (actor->attack_mon >= 0) std::erase_if(around.held, [&](const auto& mark) { return mark.first == &monsters[std::size_t(actor->attack_mon)].landing_mark; });   // its leap's landing is its own stamp
            const Hero* hero_target = actor->attack_mon < 0 ? hero_of(actor->attack_player) : nullptr;
            const UnitState* target = actor->attack_mon >= 0 ? &monsters[std::size_t(actor->attack_mon)].unit : hero_target ? &hero_target->player : nullptr;
            auto route = player_walk(*level, actor->player.x, actor->player.y, actor->move_x, actor->move_y, target != nullptr, around, &actor->player, target);
            actor->smove = { actor->move_x, actor->move_y, cells_per_sec(float(velocity) / 256.f), true, false, std::move(route) };
            actor->seq_loop = d2d::rules::kWholeLoop;               // the run starts over until it reaches (FUN_005cf900)
            actor->pmode_until = ~0u;
            actor->charge_next_do = now_ms + 40;                    // the node's flag 1; row 0's event a frame on
        }
    }

auto Fight::seq_at(std::uint32_t now_ms) const -> std::size_t {
        const auto frame_index = std::size_t((now_ms - actor->player.mode_ms) / actor->seq_frame_ms);
        return d2d::rules::seq_row(frame_index, actor->seq.size(), actor->seq_loop);
    }

auto Fight::seq_events(std::uint32_t now_ms, int event) const -> int {
        const auto frame_index = std::size_t((now_ms - actor->player.mode_ms) / actor->seq_frame_ms);
        const auto per = std::ranges::count(actor->seq, event, &d2d::rules::SeqFrame::event);
        const auto last = actor->seq_loop ? frame_index : std::min(frame_index, actor->seq.size() - 1);
        int events = actor->seq_loop ? int(last / actor->seq.size() * std::size_t(per)) : 0;
        for (std::size_t k = 0; k <= last % (actor->seq_loop ? actor->seq.size() : ~std::size_t{ 0 }) && k < actor->seq.size(); ++k) events += actor->seq[k].event == event;
        return events;
    }

auto Fight::seq_view(std::uint32_t now_ms) const -> std::pair<int, std::uint32_t> {
        const auto& frame = actor->seq[seq_at(now_ms)];
        const auto mpf = player_anim(frame.mode).ms_per_frame();
        return { frame.mode, now_ms - mpf * frame.frame - mpf / 2 };
    }

// FUN_0057edd0 lets a new mode start over SQ (0x12) when FUN_0057ed90
// finds the current skill's seqinput (record +0x16) nonzero; the client
// sends one only from that frame on (press_open). The new mode replaces the
// sequence: nothing more of it plays, as a get-hit's cut (cancel_swing).
// The gate is asked where the mode is run: the host's World::apply, and a
// game.exe host's joined client on its swing for show (session/net.cpp); a
// d2d host's LAN client runs no mode of its own and sends as it's pressed.
auto Fight::sequence_open() const -> bool {
        const auto* skill = game_data->skills.get(actor->swing_skill);
        return !actor->seq.empty() && actor->pmode >= 0 && skill && skill->anim == "SQ" && skill->seqinput != 0;
    }

auto Fight::cut_sequence(std::uint32_t now_ms) -> void {
        cancel_swing();
        actor->strafe_left = 0;
        actor->pmode = -1; actor->player.mode_ms = now_ms;
        actor->attack_mon = actor->attack_player = -1;
    }

// FUN_00464600 for the acting player (rules::press_goes) by its mode; a
// sequence (d2d's mode with frames in Hero::seq) is SQ, its frame (unit
// +0x38) in 256ths from the mode's start (Hero::seq_since: a
// breath's do re-filed, FUN_00553c70, moves +0x44, not +0x38), round again
// when it loops. A held breath's next cast is the same mode, so FUN_00624690
// doesn't restart the sequence (FUN_00621260 runs only on a change, through
// FUN_00624390); its client start puts the position at row 8 instead
// (cltstfunc 15, FUN_006212c0: inferno_client_start).
auto Fight::press_open(std::uint32_t now_ms) const -> bool {
        const auto* skill = game_data->skills.get(actor->swing_skill);
        // The item in hand isn't asked here: d2d's own drop takes that click (FUN_004629a0's 0 branch).
        d2d::rules::PressIn press{ .mode = actor->pmode, .char_class = actor->character.character_class };
        if (!actor->seq.empty() && actor->pmode >= 0) {
            press.mode = 0x12;
            press.sq_skill = skill && skill->anim == "SQ";
            press.seqinput = skill ? skill->seqinput : 0;
            const auto elapsed = std::uint64_t(now_ms - std::min(now_ms, actor->seq_since)) * 256 / std::max<std::uint32_t>(actor->seq_frame_ms, 1);
            const auto span = std::uint64_t(actor->seq.size()) * 256;
            press.frame = int(std::min<std::uint64_t>(actor->seq_loop ? elapsed % span : elapsed, 0x7fffffff));
        }
        return d2d::rules::press_goes(press);
    }

// The swing's animation: KK for kicks, S1 for Smite, else A1. An SQ
// skill plays mode 0x12 (its start sets it: skills.md, Whirlwind's start)
// and is drawn by its sequence's frames (view_seq, draw.cpp); with no
// frames for the weapon it swings once, A1.
auto Fight::swing_mode() const -> int {
        const auto* skill = game_data->skills.get(actor->swing_skill);
        if (!skill || actor->swing_skill == 0) return kModeA1;
        if (skill->anim == "SQ" && !skill_sequence().empty()) return kModeSQ;
        // FUN_004cc5b0 dispatches S3 / S4 player attacks too (Barbarian / Assassin);
        // Skills.txt also uses S3 for the Druid's Rabies and Hunger attacks.
        return skill->anim == "KK" ? kModeKK : skill->anim == "S1" ? kModeS1 : skill->anim == "S3" ? kModeS3 : skill->anim == "S4" ? kModeS4 : kModeA1;
    }

// What the swing's skill adds to the blow: the Bash family's toht,
// calc1 damage %, calc2 damage after, SrcDam, ResultFlags' knockback;
// a Dragon Talon kick: toht, ln12 damage % (FUN_005d5880), the skill's
// physical damage (the last kick's knockback: knockback_on, FUN_005d5a30).

// A finisher's charges add their stat 325 to-hit (add_charges), Dragon
// Flight's too (progressive_tohit). Their states and conversion come
// too: an EType stun skill (Stun) its elemental length as the stun,
// calc4 % of the physical to the element (Concentrate's magic;
// skill_swing), and a do-2 skill's aurastate on the player for the
// swing (FUN_0056f1f0, self_state: Concentrate's skill_armor_percent,
// Berserk's).
auto Fight::swing() -> d2d::rules::Swing {
        const auto* skill = game_data->skills.get(actor->swing_skill);
        if (!skill) return {};
        if (actor->swing_skill == 0) {
            // In a wolf's or bear's shape Attack's start (FUN_0056ca40, FUN_005c8980) makes the blow with the to-hit of
            // each skill that put a shape on, at Attack's level (1: nothing enhances it).
            d2d::rules::Swing shaped;
            shaped.ar_pct = shape_to_hit(1);
            return shaped;
        }
        return skill_swing(*skill, skill_level ? skill_level(actor->swing_skill) : 1, calc_env(), true);
    }

auto Fight::shape_to_hit(int lvl) -> int {
        const auto env = calc_env();
        int percent = 0;
        for (const auto& state : actor->self_states)
            if (const auto* shape = game_data->skills.get(state.skill); shape && shape->srvdofunc == ServerDoFunction::kShapeShift)
                percent += d2d::rules::skill_tohit(game_data->skills, *shape, env, lvl);
        return percent;
    }

// Rabies' start (FUN_005c79e0, tools/emu/rabies_rolls.py): one to-hit roll at the skill's rating, and on a miss the skill
// doesn't start: no mana, no swing (FUN_0056faf0 puts the player back to neutral).
auto Fight::rabies_starts(const d2d::rules::Skill& skill) -> bool {
        const int lvl = skill_level ? skill_level(skill.id) : 1, clvl = int(actor->character.stats.get(d2d::d2s::kLevel));
        const d2d::rules::Swing roll{ .ar_pct = d2d::rules::skill_tohit(game_data->skills, skill, calc_env(), lvl), .roll_only = true };
        if (actor->attack_mon >= 0 && std::size_t(actor->attack_mon) < monsters.size()) {
            auto& target = monsters[std::size_t(actor->attack_mon)];
            return target.targetable() && target.align != 2 && melee_reach_to(target, true)
                && d2d::rules::player_blow(blow_fighter(&skill), target_of(std::size_t(actor->attack_mon)), clvl, actor->seed, roll, nullptr, &target.seed).hit;
        }
        Hero* struck = hero_of(actor->attack_player);
        return struck && may_strike(*struck) && melee_reach_to(*struck, true)
            && d2d::rules::player_blow(blow_fighter(&skill), player_struck(*struck), clvl, actor->seed, roll, nullptr, &struck->seed).hit;
    }

// Rabies' do on a hit start (FUN_005c7c20): a plain blow with its own roll, at the shapes' to-hit for the skill's level
// (FUN_005c8980), which may miss; the disease all the same (FUN_005c8ad0); then a record of the skill's poison alone,
// sure to land, over 10 frames at least.
auto Fight::rabies_blows(const d2d::rules::Skill& skill, const d2d::rules::Target& target, d2d::rules::Rng& struck_seed) -> std::pair<d2d::rules::Blow, d2d::rules::Blow> {
        const int lvl = skill_level ? skill_level(skill.id) : 1, clvl = int(actor->character.stats.get(d2d::d2s::kLevel));
        auto bite = d2d::rules::player_blow(blow_fighter(nullptr), target, clvl, actor->seed, { .ar_pct = shape_to_hit(lvl) }, nullptr, &struck_seed);
        const auto env = calc_env();
        auto disease = d2d::rules::disease_blow({ d2d::rules::elem_damage(game_data->skills, skill, env, lvl, false, 0, true),
                                                  d2d::rules::elem_damage(game_data->skills, skill, env, lvl, true, 0, true) },
                                                d2d::rules::elem_length(game_data->skills, skill, env, lvl), target, actor->seed);
        return { std::move(bite), std::move(disease) };
    }

// A melee skill's hit at `lvl` with `env`'s calcs: swing()'s, and the
// merc's (Jab, Bash, Stun). `by_player`: Smite's Holy Shield damage reads the player's state.
auto Fight::skill_swing(const d2d::rules::Skill& skill_row, int lvl, const d2d::rules::CalcEnv& env, bool by_player) -> d2d::rules::Swing {
        d2d::rules::Swing swing;
        const auto* skill = &skill_row;
        const auto& skill_tables = game_data->skills;
        swing.ar_pct = d2d::rules::skill_tohit(skill_tables, *skill, env, lvl);
        swing.hit_class = skill->hit_class;
        if (skill->srvstfunc == ServerStartFunction::kChargeUp) return swing;                   // a charge-up: a plain hit at its to-hit (FUN_005d3490)
        if (skill->srvstfunc == ServerStartFunction::kDragonTail) {                            // Dragon Tail: a kick (FUN_005d7090 -> FUN_005d54b0)
            swing.kick = true;
            swing.skill_lo = d2d::rules::skill_phys(skill_tables, *skill, env, lvl, false);
            swing.skill_hi = d2d::rules::skill_phys(skill_tables, *skill, env, lvl, true);
            return swing;
        }
        if (skill->srvstfunc == ServerStartFunction::kDragonTalon || skill->srvdofunc == ServerDoFunction::kDragonFlight) {
            // Dragon Flight's kick (do 52, FUN_005d7850) builds as a Dragon
            // Talon kick (FUN_005d54b0, ED ln12), without its knockback.
            swing.kick = true;
            swing.ed_pct = d2d::rules::calc_ln(skill->par[0], skill->par[1], lvl);
            swing.skill_lo = d2d::rules::skill_phys(skill_tables, *skill, env, lvl, false);
            swing.skill_hi = d2d::rules::skill_phys(skill_tables, *skill, env, lvl, true);
            // Talon's last kick rolls its knockback as it lands (knockback_on, build_blow / pet_strike's callers).
        } else if (skill->srvdofunc == ServerDoFunction::kSmite) {                    // Smite (FUN_005ce9f0): calc1 ED, calc2 stun
            swing.ar_pct = 0;
            swing.smite = true;
            // With Holy Shield up (state 0x65), its damage (MinDam..MaxDam by level) joins the shield's; no other
            // state's skill is asked (FUN_00639df0(unit, 0x65), 0x5ceabc).
            for (const auto& state : actor->self_states)
                if (const auto* self_skill = skill_tables.get(state.skill); by_player && self_skill && self_skill->aurastate == "holyshield") {
                    swing.skill_lo = d2d::rules::skill_phys(skill_tables, *self_skill, env, state.level, false);
                    swing.skill_hi = d2d::rules::skill_phys(skill_tables, *self_skill, env, state.level, true);
                }
            swing.ed_pct = d2d::rules::eval_calc(skill_tables, skill->calc[0], env, skill->id, lvl);
            swing.stun_ticks = d2d::rules::eval_calc(skill_tables, skill->calc[1], env, skill->id, lvl);
            swing.knockback = (skill->result_flags & 8) != 0;
        } else if (skill->srvdofunc == ServerDoFunction::kRepeatedHit) {                     // Zeal's hit (FUN_005dbc60): calc2 ED, no ResultFlags
            swing.ed_pct = d2d::rules::eval_calc(skill_tables, skill->calc[1], env, skill->id, lvl);
            if (skill->etype >= 0 && skill->etype < 5)
                if (const int converted = d2d::rules::eval_calc(skill_tables, skill->calc[3], env, skill->id, lvl); converted > 0) { swing.conv_type = skill->etype; swing.conv_pct = converted; }
        } else if (skill->srvstfunc == ServerStartFunction::kSacrifice) {                     // Sacrifice (FUN_005ce790): calc1 ED on the weapon's physical
            swing.ed_pct = d2d::rules::eval_calc(skill_tables, skill->calc[0], env, skill->id, lvl);
            swing.srcdam = skill->srcdam;
            swing.knockback = (skill->result_flags & 8) != 0;
        } else if (skill->srvstfunc == ServerStartFunction::kVengeance) {                     // Vengeance (FUN_005cfe10)
            const auto mastery = [&](int stat) { return env.stat ? env.stat(stat) : 0; };   // the user's stats 329 / 331 / 330
            swing.vengeance = true;
            swing.fire_pct = d2d::rules::vengeance_pct(d2d::rules::eval_calc(skill_tables, skill->calc[0], env, skill->id, lvl), mastery(d2d::d2s::kPassiveFireMastery));
            swing.cold_pct = d2d::rules::vengeance_pct(d2d::rules::eval_calc(skill_tables, skill->calc[1], env, skill->id, lvl), mastery(d2d::d2s::kPassiveColdMastery));
            swing.ltng_pct = d2d::rules::vengeance_pct(d2d::rules::eval_calc(skill_tables, skill->calc[2], env, skill->id, lvl),
                                                       mastery(d2d::d2s::kPassiveLightningMastery));
            swing.cold_len = d2d::rules::elem_length(skill_tables, *skill, env, lvl);
        } else {                                             // Bash's family (32), Power Strike (6), Berserk (39)
            // Jab (FUN_005db2d0), Dragon Claw (FUN_005d6200), Frenzy
            // (FUN_005d8b10) and Double Swing (Bash's FUN_005d7ea0) build
            // the same way on each hit.
            // Power Strike's start (FUN_005da940) passes no to-hit bonus and
            // no ResultFlags; only Bash's adds calc2 after the damage
            // (Berserk's calc2 is its state's length). Lightning Strike's
            // (srvstfunc 10, FUN_005db020) builds as Power Strike's: to-hit
            // with no bonus (FUN_0057ec10(t, 0, 0) at 0x5db095), on a hit the
            // element's min + rand(max - min) on the caster's seed (0x5db0aa..
            // 0x5db0cc; skill_element), calc1 the damage % (+0xc), calc4 % to
            // the EType (+0x68 / +0x65) and HitClass (0x80 when blank, the
            // same get-hit divisor as 0: get_hit_divisor).
            const bool no_bonus = skill->srvstfunc == ServerStartFunction::kElementalStrike || skill->srvstfunc == ServerStartFunction::kLightningStrike;
            if (no_bonus) swing.ar_pct = 0;
            swing.ed_pct = d2d::rules::eval_calc(skill_tables, skill->calc[0], env, skill->id, lvl);
            if (skill->srvstfunc == ServerStartFunction::kBuildHit || skill->srvdofunc == ServerDoFunction::kDoubleSwing) swing.flat = d2d::rules::eval_calc(skill_tables, skill->calc[1], env, skill->id, lvl);
            swing.srcdam = skill->srcdam;
            swing.knockback = (!no_bonus && (skill->result_flags & 8) != 0) || skill->srvdofunc == ServerDoFunction::kCharge || skill->srvdofunc == ServerDoFunction::kLeapAttack;
            // FUN_005d7ea0 on a hit: EType stun stands the target for the
            // skill's elemental length (FUN_0056e0c0 -> FUN_0056c8e0 case
            // 9); another element with calc4 > 0 takes calc4 % of the
            // physical (Concentrate: Berserk's level to magic).
            if (skill->etype == 5) swing.stun_ticks = d2d::rules::elem_length(skill_tables, *skill, env, lvl);
            else if (skill->etype >= 0)
                if (const int converted = d2d::rules::eval_calc(skill_tables, skill->calc[3], env, skill->id, lvl); converted > 0) { swing.conv_type = skill->etype; swing.conv_pct = converted; }
        }
        return swing;
    }

// FUN_0057ac50 gives every unit the same one-poison-at-a-time state: the
// stronger per-frame hpregen loss replaces the old value and its end time.
// A monster may be the target of another monster's record too (Fight::world).
static void apply_monster_poison(Monster& target, double rate, int poison_ticks, std::uint32_t now_ms, int owner) {
        if (rate > 0 && (now_ms >= target.poison_until || rate >= target.poison_rate)) {
            target.poison_rate = rate;
            target.poison_until = now_ms + std::uint32_t(poison_ticks) * 40;
            target.poison_owner = owner;                   // the new list's owner
        }
    }

void apply_monster_foe_poison(Monster& target, int poison, int poison_ticks, std::uint32_t now_ms) {
        apply_monster_poison(target, poison / (256.0 * 40.0), poison_ticks, now_ms, -1);
    }

// A hit on monster i (the player's or the merc's): blocked, it blocks; otherwise the damage, life/mana leech
// (the player's), poison and bleeding over time, a chill, a knockback.
// `striker`: the Foe::id it came from (-1 none), kept even on a miss or

// MonStats BaseId sandleaper1 (mon_bin[0x4e], FUN_00463860).
// 0x63e8d0: asked again as it dies.
static bool sand_leaper(const GameData& game_data, const Monster& monster) {
        if (monster.type < 0 || std::size_t(monster.type) >= game_data.monsters.types.size()) return false;
        constexpr std::size_t kSandLeaperBinId = 0x4e;
        const int sandleaper_base = kSandLeaperBinId < game_data.mon_bin.size() ? int(game_data.mon_bin[kSandLeaperBinId])
                                  : game_data.mon_bin.empty()                   ? int(kSandLeaperBinId)
                                                                                 : -1;
        const int base = game_data.monsters.types[std::size_t(monster.type)].base;
        return base >= 0 && base == sandleaper_base;
    }

// A hit on monster i (the player's or the merc's): blocked, it blocks;
// otherwise the damage, life/mana leech (the player's), poison and
// bleeding over time, a chill, a knockback. A kill counts. False when
// nothing landed: a miss, a block, a target out of reach (under the sand,
// aloft) or converted (FUN_00554200); no thorns come back then.
// `striker`: the Foe::id it came from (-1 none), kept even on a miss or
// a block (FUN_0057c6c0 → FUN_00621d50, before the result's flags).
// Event 7 (domeleeattack, FUN_0057d4f0 0x57d60d) goes to the striker after FUN_0057c6c0's hit events and before
// FUN_0057cee0 takes the life (0x57d658), so its skill on attack rolls before a kill's skill on kill.
auto Fight::land(std::size_t monster_index, const d2d::rules::Blow& blow, bool by_player, std::uint32_t now_ms, int striker, bool attack_event) -> bool {
        using namespace d2d::d2s;
        if (monster_index >= monsters.size()) return false;
        auto& target = monsters[monster_index];
        const auto raise_attack_event = [&] {
            if (attack_event) item_event_skills(d2d::rules::kStatSkillOnAttack, striker == merc_foe_id(), int(monster_index), true, true, now_ms);
        };
        if (!target.takes_blow()) { raise_attack_event(); return false; }   // under the sand, aloft: nothing reaches it; or converted (FUN_00554200)
        if (mode_live(target)) target.struck_by = striker;                  // FUN_00621d50: not once it's dying (FUN_005541b0)
        // Prevent Monster Heal (FUN_0057d810, run as the to-hit roll passes):
        // a player's only, not on the ubers (hcIdx 704..709); state 0x34
        // for 120 000 frames.
        const int target_bin = mon_bin_id_of(*game_data, target.type);
        if (blow.prevent_heal && striker == player_foe_id() && (target_bin < 704 || target_bin > 709)) target.no_heal_until = now_ms + 120'000u * 40;
        if (blow.blocked && !blow.hit) { raise_attack_event(); block_anim(*game_data, target, now_ms); return false; }
        if (!blow.hit) { raise_attack_event(); return false; }
        target.hit_class = blow.hit_class;
        if (blow.monster_crit && !d2d::rules::crit_mark(target.hit_class)) d2d::rules::add_one_shot(target.one_shots, d2d::rules::kDoubleDamage, now_ms);
        if (by_player && striker != merc_foe_id()) {   // the merc's own blows (its skill missiles too) leech for it alone (below)
            auto& life = actor->character.stats.values[kLife];
            auto& mana = actor->character.stats.values[kMana];
            const auto life_before = life, mana_before = mana;
            // FUN_0057a980 and FUN_0057aa00 write nothing for points < 1 (a wrapped mul_div can be negative)
            if (blow.life > 0) life = std::min(actor->character.stats.values[kMaxLife], life + std::int64_t(blow.life));
            if (blow.mana > 0) mana = std::min(actor->character.stats.values[kMaxMana], mana + std::int64_t(blow.mana));
            if (life > life_before) cues.cue_on(unit_key(kSoundOnPlayer, actor->id), "impact_steal_life", now_ms, actor->player.x, actor->player.y);
            if (mana > mana_before) cues.cue_on(unit_key(kSoundOnPlayer, actor->id), "impact_steal_mana", now_ms, actor->player.x, actor->player.y);
        }
        // The merc's own leech (FUN_0057c420: a hireling striker, 0x57c58a..0x57c597, takes the player's path without
        // the steal divisors: merc_target, for its swings, plain shots and skill missiles) heals it through FUN_0057a980:
        // not when it's dying, up to its max.
        // FUN_0057a980 refuses under state 0x5c (death_delay), which only a unit killed under 0x36 (uninterruptable) gets
        // (FUN_0057cee0's kill flag, FUN_005a6920 at 0): d2d's merc never has 0x36 (Monster::uninterruptable: a whirl,
        // a leap or a nest), so no merc is under 0x5c here.
        // Its mana half: merc_mana_back.
        if (striker == merc_foe_id() && blow.life > 0 && actor->merc && mode_live(*actor->merc))
            actor->merc->set_life_fine(int(std::min<std::int64_t>(std::int64_t(merc_max_life()) << 8, std::int64_t(actor->merc->life_fine()) + blow.life)));
        if (striker == merc_foe_id()) merc_mana_back(blow.mana);
        // One poison at a time, the stronger wins (FUN_0057ac50); at 0 life
        // the monster dies to it, the kill the poisoner's (FUN_005a6920).
        apply_monster_poison(target, double(blow.poison) / (std::max(blow.poison_ticks, 1) * 40.0), blow.poison_ticks, now_ms, actor->id);
        // Chilled (state 11, FUN_0057af80): not at coldeffect 0, the length
        // over MonsterColdDivisor when it's negative, at least a tick, only
        // ever lengthened (a running chill's end, FUN_00625330, takes a later
        // one only, FUN_00625310). Then rand % 100 < 20 on the monster's seed puts state
        // 107 (shatter) on, else off; never on a deadCol monster (MonStats2 flag 19).
        // A death under it shatters (boss_events, rules::shatter_rows).
        const auto* target_type = mon_type_at(*game_data, target.type);
        const auto target_diff = std::size_t(std::clamp(target.difficulty, 0, 2));
        if (const int cold_effect = target_type ? target_type->diff[target_diff].cold_effect : 0; blow.chill_ticks > 0 && cold_effect != 0) {
            const int divisor = game_data->cold_divisor[target_diff];
            const int ticks = std::max(cold_effect < 0 && divisor != 0 ? blow.chill_ticks / divisor : blow.chill_ticks, 1);
            target.chill_until = std::max(target.chill_until, now_ms + std::uint32_t(ticks) * 40);
            target.shatter = target.seed.next() % 100 < 20 && !target.npc.dead_col;
        }
        // Stunned (state 21, FUN_0057aae0): it stands until the stun ends, a
        // new stun resetting the length (the running node's end set anew,
        // FUN_00625310 at 0x57ac28). A special monster (champion, unique,
        // superunique: monster data +0x16 & 8, FUN_005a0180) shrugs it off
        // 90 % of the time (the attacker's seed: d2d_unit_stun's param_1, 0x57ab17); MonStats boss (+0xc & 0x40,
        // FUN_0063e9f0) or Velocity 0 (+0x32) can't be stunned; 250 frames at
        // most (the hirelings' 13, FUN_0063ee90, is for mercs struck). The
        // gear's stun length (stat 66) comes in the blow (rules::player_blow).
        if (const auto* stun_type = target_type;
            blow.stun_ticks > 0 && (!stun_type || (!stun_type->boss_column && stun_type->velocity != 0))) {
            const bool special = target.boss != d2d::rules::Boss::none && target.boss != d2d::rules::Boss::minion;
            if (!special || striker_seed(striker).next() % 100 >= 90) target.stun_until = target.stunned_until = now_ms + std::uint32_t(std::min(blow.stun_ticks, 250)) * 40;
        }
        // Its striker's gear item_slow (ItemStatCost item_slow's events, func 19, FUN_005c0310; FUN_0057c6c0 raises
        // domeleedamage / domissiledamage on the striker as the hit lands, event 5 / 6): state 0x18 on the target,
        // held to 50 on a champion, unique, superunique or MonStats boss, 90 on another (rules::item_slow).
        // A fan's side missile skips this event-6 effect through missile_owner_event_fighter
        // (FUN_0059fa30 -> FUN_005ad730 -> FUN_0057c6c0).
        if (const auto* slow_type = target_type; blow.slow != 0 && slow_type) {
            const bool special = target.boss != d2d::rules::Boss::none && target.boss != d2d::rules::Boss::minion;
            if (const int slow = d2d::rules::item_slow(blow.slow, 1, special, slow_type->boss_column, false, target.boss == d2d::rules::Boss::superunique))
                put_slow(*game_data, target, slow, now_ms);
        }
        item_hit_events(monster_index, blow, striker, now_ms);
        if (blow.bleed) {
            target.bleed_rate = blow.bleed_fine / (256.0 * 40);                   // 256ths a frame, 40 ms a frame
            target.bleed_until = now_ms + std::uint32_t(d2d::rules::kOpenWoundsFrames) * 40;
            target.bleed_owner = actor->id;
        }
        // Life Tap: whoever dealt the hit heals (rules::life_tap_life). FUN_005c61e0 takes any player or monster
        // striker that isn't dying (0x5c620a, FUN_005541b0), so the merc and the pets too.
        if (const auto* curse = target.curse.skill >= 0 ? game_data->skills.get(target.curse.skill) : nullptr; curse && curse->auratarget == "lifetap") {
            const int damage_fine = blow.phys_fine, pct = calc(*curse, curse->calc[0], target.curse.level);   // the hit's +8: its physical
            if (striker == player_foe_id() && !dead())
                actor->character.stats.values[kLife] = d2d::rules::life_tap_life(actor->character.stats.values[kLife], actor->character.stats.values[kMaxLife], damage_fine, pct);
            else if (striker == merc_foe_id() && actor->merc && mode_live(*actor->merc))
                actor->merc->set_life_fine(int(d2d::rules::life_tap_life(actor->merc->life_fine(), std::int64_t(merc_max_life()) << 8, damage_fine, pct)));
            else if (const auto pet = std::ranges::find_if(actor->pets, [&](const Pet& each) { return each.monster.id == striker; }); pet != actor->pets.end() && mode_live(pet->monster))
                pet->monster.set_life_fine(int(d2d::rules::life_tap_life(pet->monster.life_fine(), pet->monster.max_life_fine(), damage_fine, pct)));
        }
        raise_attack_event();
        if (blow.soft) { target.left_mode = "hit"; target.struck_event = target.struck_event || target.mode != "GH"; }   // event 4 tests mode 3 at the hit
        // A pet's kill raises its event 9 on the pet, which wears no gear (KillRecord::none).
        if (blow_hurt(*game_data, target, blow, now_ms, !blow.no_get_hit)) {
            const bool by_pet = std::ranges::any_of(actor->pets, [&](const Pet& each) { return each.monster.id == striker; });
            killed(monster_index, now_ms, true, by_pet ? KillRecord::none : blow.weapon ? KillRecord::weapon : KillRecord::other);
            return true;
        }
        // Knockback (result flag 8): a monster with GH and KB modes
        // (MonStats2, FUN_0046c140 bits 3 / 13; else it's a GH) goes into
        // KB (LAB_005a77d0): path type 8, 5 subtiles on from the attacker,
        // a Sand Leaper (class 0x4e) 10.
        // It slides there a subtile a frame (knock_slide: FUN_00623f50's KB
        // velocity 0x1000) till the path's end or the KB mode's (LAB_005a8630),
        // then plays GH (FUN_005a8520; a Sand Leaper thinks 15 frames on, 45
        // stunned): monster_update.
        // Any hit that has a get-hit throws a Sand Leaper back (FUN_005a54f0), unless it's frozen.
        const bool knocked = blow.knockback || (!blow.no_get_hit && now_ms >= target.frozen_until && sand_leaper(*game_data, target));
        if (knocked) knock_back(target, actor->player.x, actor->player.y, now_ms);
        struck_event(target, knocked);
        return true;
    }

// FUN_0057cee0's monster branch past a block: flag 8 on a monster with KB
// (FUN_0046c140; else the flag becomes 4) puts it in KB and returns; flag 4
// tests the get-hit (FUN_0057cb00, or state 0x15) and sets mode 3 when it
// takes, then raises event 4 (FUN_005a43a0) either way. The mods' hook 4
// (FUN_005a2ba0) tests mode 3, so only a landed hit with no get-hit, out
// of one, sets off Lightning Enchanted's bolts.
auto Fight::struck_event(Monster& target, bool knockback) const -> void {
        if (!mode_live(target) || target.mode == "GH") return;
        if (const auto* type_info = mon_type_at(*game_data, target.type);
            knockback && type_info && type_info->can_get_hit && type_info->can_knock_back) return;
        target.struck_event = true;
    }

// Each record raises its own event 4 (FUN_0057cee0 runs once a record), so a
// blow out of GH keeps its event though a later one in the tick puts it in GH.
// The knockback is the tick's: d2d keeps none per blow.
auto Fight::take_blows(Monster& struck, const Foe& foe, std::uint32_t now_ms) -> bool {
        // Foe::poison is the record's per-frame value in 256ths; Blow::poison
        // above is a total over its length, so the two paths intentionally
        // have different conversions to life per millisecond.
        apply_monster_foe_poison(struck, foe.poison, foe.poison_ticks, now_ms);
        put_goo(struck, foe.goo_frames, now_ms);
        if (foe.flashed >= 0) d2d::rules::add_one_shot(struck.one_shots, foe.flashed, now_ms);
        for (const auto& blow : foe.blows) {
            const int taken = soak(struck, blow.physical << 8, blow.damage << 8);
            if (hurt(*game_data, struck, taken >> 8, now_ms, taken & 255, blow.hit_class, blow.marked)) return true;
            struck_event(struck, bool(foe.knocked_from));
        }
        return false;
    }

// A monster's knockback (LAB_005a77d0): with mGH and mKB (FUN_0046c140
// bits 3 and 13, bounds-checking target.type), skips DT mode (0x5a7814), else
// path type 8 (FUN_00648cf0) of length 5, 10 for mon_bin[0x4e] BaseId
// sandleaper1 (FUN_00463860 -> FUN_00648e40, path +0x90), built by FUN_0067a000
// (rules::knockback_point, cut where it's blocked by rules::straight_line),
// then mode KB (FUN_00553570 0xd) whether it moves or not. The cut asks the
// level's collision only; game.exe's (FUN_0064d910) also holds the units standing there.
auto Fight::knock_back(Monster& target, float from_x, float from_y, std::uint32_t now_ms) -> void {
        if (target.type < 0 || std::size_t(target.type) >= game_data->monsters.types.size()) return;
        const auto& type_info = game_data->monsters.types[std::size_t(target.type)];
        if (!type_info.can_get_hit || !type_info.can_knock_back || target.mode == "DT") return;
        const int distance = sand_leaper(*game_data, target) ? 10 : 5;
        const int x = int(std::floor(target.unit.x * 5)), y = int(std::floor(target.unit.y * 5));
        auto end = d2d::rules::knockback_point(x, y, int(std::floor(from_x * 5)), int(std::floor(from_y * 5)), distance);
        // game.exe's subtiles are never negative; a monster carried across
        // levels (monsters_cross) can be, so the 16-bit point is undone into
        // a step from (x, y), at most dist / 2 + 1 long.
        end = { x + int(std::int16_t(end.first - x)), y + int(std::int16_t(end.second - y)) };
        const auto blocked = [&](int at_x, int at_y) { return level && level->unit_blocked((float(at_x) + 0.5f) / 5, (float(at_y) + 0.5f) / 5, target.unit.shape); };
        static_cast<void>(d2d::rules::straight_line(x, y, end, blocked));   // only the cut point matters, not whether the line was clear
        const bool moves = end != std::pair{ x, y };
        target.leap_from_x = target.unit.x; target.leap_from_y = target.unit.y;
        target.leap_to_x = moves ? (float(end.first) + 0.5f) / 5 : target.unit.x;
        target.leap_to_y = moves ? (float(end.second) + 0.5f) / 5 : target.unit.y;
        target.leaping = false;
        set_mode(*game_data, target, "KB", now_ms);
    }

auto Fight::monster_dots(std::uint32_t now_ms, float elapsed) -> void {
        for (std::size_t i = 0; i < monsters.size(); ++i) {
            auto& monster = monsters[i];
            if (!monster.alive() || monster.away) continue;
            // Life's one rate (FUN_005a6920, every frame): its regen (stat 0x4a)
            // less poison and bleeding; a gain held back under state 0x34 and at full life.
            const double net = (now_ms < monster.poison_until ? monster.poison_rate : 0) + (now_ms < monster.bleed_until ? monster.bleed_rate : 0)
                             - monster.stats.regen / (256.0 * 40);
            const bool full = monster.hit_points == monster.stats.hit_points && monster.life_frac == monster.max_life_frac;
            if (net <= 0 && (now_ms < monster.no_heal_until || full)) { monster.dot_acc = 0; continue; }
            monster.dot_acc += net * elapsed * 1000;
            const int whole = int(monster.dot_acc);
            if (whole == 0) continue;
            monster.dot_acc -= whole;
            if (whole < 0) heal(monster, -whole);
            else monster.hit_points -= whole;
            if (!monster.alive()) {
                // The kill is its poison's owner's, else its bleeding's (FUN_0057e7b0 on the state list's owner): that
                // player's experience and quest credit; a monster's poison, nobody's. The owner is the list's type and
                // id (FUN_00625250, FUN_006252b0), the unit FUN_00552f60 finds by them (0x57e81d..0x57e830); here a
                // Hero::id, -1 for a monster's.
                set_mode(*game_data, monster, "DT", now_ms);
                const int owner = now_ms < monster.poison_until ? monster.poison_owner : now_ms < monster.bleed_until ? monster.bleed_owner : actor->id;
                const auto found = std::ranges::find(heroes, owner, [](const Hero* hero) { return hero->id; });
                if (owner < 0 || found == heroes.end()) { killed(i, now_ms, false); continue; }   // a monster's, or the player's gone
                Hero& was = *actor;
                act_as(**found);
                killed(i, now_ms);
                act_as(was);
            }
        }
    }

auto Fight::strike(std::uint32_t now_ms) -> void {
        if (const auto* skill = game_data->skills.get(actor->swing_skill); skill && missile_skill(*skill)) {   // Magic Arrow: the bow's action frame
            if (!actor->pstruck && now_ms >= actor->player.mode_ms + action_at()) {
                actor->pstruck = true;
                // Strafe's do (12, FUN_005dba40) on each action frame: one arrow; with arrows left the swing
                // starts over (FUN_0056e210, Param6 +0x15c through FUN_004f4110: 50 % of the frames kept).
                const bool strafing = skill->srvdofunc == ServerDoFunction::kStrafe && actor->strafe_left > 0;
                if (strafing) strafe_shot(*skill, now_ms);
                else if (skill->use_mana_on_do && !can_pay(*skill)) actor->owed = {};   // no do without its mana (FUN_0056f7f0)
                else { settle_cast(); do_sounds(now_ms); fire(*skill, now_ms); start_delay(now_ms); }
                // 0x4c76d0
                if (skill->srvdofunc == ServerDoFunction::kStrafe && actor->strafe_left > 0) restart_swing(skill->par[5], now_ms);
            }
            return;
        }
        // Double Throw's sequence (FUN_005d88b0 on each event): one hand's weapon a throw, by FUN_00535bc0's
        // weapsel 3 (the left on the even event, as blow_fighter).
        if (const auto* skill = game_data->skills.get(actor->swing_skill); skill && skill->srvdofunc == ServerDoFunction::kDoubleThrow && !actor->seq.empty()) {
            const int due = seq_events(now_ms);
            while (actor->seq_struck < due) {
                ++actor->seq_struck;
                if (actor->seq_struck == 1) { settle_cast(); do_sounds(now_ms); start_delay(now_ms); }   // the cost cast_missile owed, once
                throw_hand(*skill, cast_level(skill->id), actor->seq_struck % 2 == 0 ? d2d::d2s::body_location::kLeftArm : d2d::d2s::body_location::kRightArm, now_ms);
            }
            return;
        }
        if (const auto* skill = game_data->skills.get(actor->swing_skill); skill && (skill->srvdofunc == ServerDoFunction::kThrow || skill->srvdofunc == ServerDoFunction::kLeftHandThrow || skill->srvdofunc == ServerDoFunction::kDoubleThrow)) {   // the throws (TH)
            if (!actor->pstruck && now_ms >= actor->player.mode_ms + action_at()) { actor->pstruck = true; do_sounds(now_ms); spot(*skill, now_ms); start_delay(now_ms); }
            return;
        }
        if (!actor->seq.empty()) {
            // The client runs the skill's do on each event 1..4 frame (LAB_004af4d0 ->
            // FUN_004c68f0); Jab's (cltdofunc 16, FUN_004f4590) plays dosound a on the
            // event-3 ones, before some of its thrusts.
            if (const auto* skill = game_data->skills.get(actor->swing_skill); skill && skill->clt_do_func == 16)
                for (const int sounds = seq_events(now_ms, 3); actor->seq_sounded < sounds; ++actor->seq_sounded)
                    cues.cue_on(unit_key(kSoundOnPlayer, actor->id), skill->do_sound_a, now_ms, actor->player.x, actor->player.y);
            const int due = seq_events(now_ms);
            while (actor->seq_struck < due) {
                ++actor->seq_struck;
                // Dragon Flight's do (FUN_005d7850) on each event: the row it is read on (unit +0x38 >> 8,
                // rules::seq_step_row) odd kicks, even flies (its events on rows 9 and 14: at 256 the kick,
                // then the flight). The cost cast_missile owed is paid at the first; it starts no skill
                // delay (+0x38 past row 0, skills.md "Skill delay").
                if (const auto* skill = game_data->skills.get(actor->swing_skill); skill && skill->srvdofunc == ServerDoFunction::kDragonFlight) {
                    int row = -1;
                    for (int seen = 0; seen < actor->seq_struck && row + 1 < int(actor->seq.size());)
                        if (actor->seq[std::size_t(++row)].event == 1) ++seen;
                    if (actor->seq_struck == 1) { settle_cast(); do_sounds(now_ms); }
                    flight_part = d2d::rules::seq_step_row(std::max(row, 0), actor->seq_speed) % 2 ? 2 : 1;
                    spot(*skill, now_ms);
                    flight_part = 3;
                    continue;
                }
                // Leap's do (FUN_005da370): off on the first event, down on the second (FUN_005da120): not there yet, it
                // waits the row before (FUN_00553dc0: frame 10) and comes again.
                if (const auto* skill = game_data->skills.get(actor->swing_skill); skill && skill->srvdofunc == ServerDoFunction::kLeap) {
                    if (actor->seq_struck == 1) { do_sounds(now_ms); spot(*skill, now_ms); start_delay(now_ms); }   // paid for at its start
                    else if (actor->seq_struck == 2 && actor->leap && now_ms < actor->leap->lands) {
                        --actor->seq_struck;
                        actor->player.mode_ms += actor->seq_frame_ms;
                        actor->pmode_until += actor->seq_frame_ms;
                        break;
                    }
                    continue;
                }
                // Frenzy's do (FUN_005d8e00) puts the charge on for the blow before it (FUN_005d8c70), hit or
                // miss, then strikes (FUN_005d8b10). No current target at the swing's first event, no do.
                if (const auto* skill = game_data->skills.get(actor->swing_skill); skill && skill->srvdofunc == ServerDoFunction::kFrenzy) {
                    if (actor->seq_struck == 1) actor->frenzy_aimed = actor->attack_mon >= 0 || actor->attack_player >= 0;
                    if (actor->frenzy_aimed && actor->frenzy_landed) frenzy(*skill, now_ms);
                }
                // Frenzy's and Double Swing's second hand looks for another
                // target (FUN_0056bd10 on the odd frame, FUN_005d8e00 /
                // FUN_005d8470).
                // That blow is the left hand's weapon's (blow_fighter: FUN_00535bc0, weapsel 3).
                if (const auto* skill = game_data->skills.get(actor->swing_skill); skill && actor->seq_struck % 2 == 0 && (skill->srvdofunc == ServerDoFunction::kFrenzy || skill->srvdofunc == ServerDoFunction::kDoubleSwing))
                    other_target();
                if (const auto* skill = game_data->skills.get(actor->swing_skill); skill && moving_skill(*skill)) move_event(*skill, now_ms);
                else hit(now_ms);
            }
            return;
        }
        if (actor->pstruck || (actor->attack_mon < 0 && actor->attack_player < 0 && !actor->direct_swing)
            || now_ms < actor->player.mode_ms + action_at()) return;
        actor->pstruck = true;
        do_sounds(now_ms);
        const int struck = actor->attack_mon;
        const int struck_player = struck < 0 ? actor->attack_player : -1;
        if (const auto* skill = game_data->skills.get(actor->swing_skill); skill && actor->swing_skill != 0 && skill->srvdofunc == ServerDoFunction::kDragonTalon) {
            start_delay(now_ms);
            talon_kicks(now_ms);
            return;
        }
        hit(now_ms);
        start_delay(now_ms);
        if (const auto* skill = game_data->skills.get(actor->swing_skill); skill && actor->swing_skill != 0 && skill->srvdofunc == ServerDoFunction::kRepeatedHit) {
            if (struck >= 0) repeat_hit(struck, now_ms);
            else if (struck_player >= 0) repeat_hit_player(struck_player, now_ms);
        }
    }

// The fighter a blow swings with (FUN_00535bc0): with two weapons, the hand the skill's weapsel picks.

// FUN_00535bc0 by the skill's weapsel (+0x168) with two weapons in hand: 1 the left hand's, 3 by the
// sequence row (unit +0x38 >> 8: odd the left, the row Frenzy and Double Swing turn to another
// target on, as other_target here: the even event), 4 none (kicks: the kick fighter), else the right
// hand's (2's skill-flag 0x2000 turn to the left: Whirlwind's, the only weapsel 2, names its hand in
// blow_hand, move_event). Each hand's fighter has the other
// weapon's stats off (FUN_00623c80). One weapon or none: the player's.
auto Fight::blow_fighter(const d2d::rules::Skill* skill) const -> d2d::rules::Fighter {
        return actor->two_hands ? actor->hand_combat[std::size_t(blow_hand_of(skill))] : actor->player_combat;
    }

auto Fight::blow_hand_of(const d2d::rules::Skill* skill) const -> int {
        if (actor->blow_hand >= 0) return actor->blow_hand;
        const int weapsel = skill ? skill->weapsel : 0;
        return weapsel == 1 || (weapsel == 3 && actor->seq_struck % 2 == 0 && !actor->seq.empty()) ? 1 : 0;
    }

// A kick's fighter (FUN_00535d10 with EDX 1, tools/emu/kick_lists.py). Its own damage is made with every weapon off
// (FUN_00646280: pf_kick), then the wielded weapon's stats are back on for the rest of the blow (its elements, leech,
// crushing blow, events) if the kicker is a Barbarian or an Assassin; any other class kicks with both off.
d2d::rules::Fighter kicks_with(d2d::rules::Fighter&& wielded, const d2d::rules::Fighter& bare) {
        wielded.kick_lo = bare.kick_lo; wielded.kick_hi = bare.kick_hi; wielded.kick_pct = bare.kick_pct;
        wielded.ar_base = bare.ar_base; wielded.ar_pct = bare.ar_pct; wielded.attack_rating = bare.attack_rating;
        return std::move(wielded);
    }

auto Fight::kick_fighter() const -> d2d::rules::Fighter {
        const int cls = actor->character.character_class;
        if (cls != d2d::d2s::kBarbarian && cls != d2d::d2s::kAssassin) return actor->pf_kick;
        d2d::rules::Fighter wielded = actor->two_hands ? actor->hand_combat[0] : actor->player_combat;
        return kicks_with(std::move(wielded), actor->pf_kick);
    }

// One hand's throw (Double Throw's do, FUN_005d88b0): that slot's throwing weapon flies.

// One hand's throw of Double Throw (FUN_005d88b0): its weapon's missile (weapons.txt missiletype) at
// the cast point with calc1 damage % (stat 25) and toht (stat 19, FUN_006449f0), one of it spent; none
// left in that hand, none flies.
auto Fight::throw_hand(const d2d::rules::Skill& skill, int lvl, int slot, std::uint32_t now_ms) -> void {
        auto& items = actor->character.items;
        const auto hand = std::ranges::find_if(items, [&](const d2d::d2s::Item& item) { return item.location == d2d::d2s::item_location::kEquipped && item.slot == slot; });
        if (hand == items.end() || hand->quantity < 1) return;
        const auto found_thrown = game_data->thrown.find(hand->code);
        const auto found = found_thrown != game_data->thrown.end() ? game_data->missiles.find(found_thrown->second) : game_data->missiles.end();
        if (found == game_data->missiles.end()) return;
        auto& thrown = launch(found->second, skill, lvl, actor->player.x, actor->player.y, actor->cast_x - actor->player.x, actor->cast_y - actor->player.y,
                              found->second.range + found->second.lev_range * lvl, now_ms);
        if (level && throwing_potion(*game_data, hand->code)) lob(*level, thrown);   // the client's do 42 (FUN_004c7e10)
        thrown.ed_pct = calc(skill, skill.calc[0], lvl);
        thrown.ar_pct = d2d::rules::skill_tohit(game_data->skills, skill, calc_env(), lvl);
        spend_ammo(int(hand - items.begin()));   // FUN_0056ecb0 -> FUN_0056c3f0 -> FUN_0056c310
    }

// Dragon Talon's do (FUN_005d5a30), on the action frame: the kick its start built, if this is the first swing, then,
// with kicks left, the next one built and landed at once; with more still, the swing starts over now (FUN_0056e210,
// 100: from frame 0). So the first two land together, and calc1 kicks take calc1 - 1 swings.
// 0x4f2160: the client's: a kick fewer, the swing from frame 0 while any are left.
// At one already dead the swings run out in the air (FUN_00553540 still finds the unit, FUN_0057ec10 lands nothing).
auto Fight::talon_kicks(std::uint32_t now_ms) -> void {
        const auto aimed = [this] {
            if (actor->attack_mon >= 0) return std::size_t(actor->attack_mon) < monsters.size();
            return actor->attack_player >= 0;
        };
        if (aimed()) {
            const d2d::rules::UnitKey struck = actor->attack_mon >= 0 ? d2d::rules::UnitKey{ 1, monsters[std::size_t(actor->attack_mon)].id }
                                                                      : d2d::rules::UnitKey{ 0, actor->attack_player };
            if (actor->hit_records.find(player_key(), struck)) hit(now_ms);
        }
        if (dead()) actor->kicks_left = 0;
        if (actor->kicks_left <= 0) return;
        --actor->kicks_left;
        if (aimed()) hit(now_ms);
        else if (actor->kicks_left == 0) static_cast<void>(talon_knocks(actor->talon_column));   // the last one's roll comes all the same
        if (dead()) actor->kicks_left = 0;
        if (actor->kicks_left > 0) restart_swing(100, now_ms);
    }

// Do 13's next hit (FUN_005dbc60), on the hit's action frame: one hit
// fewer; with hits left, the next in reach above `struck` (FUN_0056bd10,
// handed the struck one's id even dead) and the swing starts over now
// (FUN_0056e210 -> FUN_00553b10, Param2 at +0x14c: from (100 - Param2) %
// of the frames played, Zeal's and Fury's 100 from frame 0); none in
// reach, the swing plays out and the hits left are lost.
auto Fight::repeat_hit(int struck, std::uint32_t now_ms) -> void {
        if (actor->kicks_left <= 0) return;
        --actor->kicks_left;
        actor->attack_mon = struck;
        other_target();
        if (actor->attack_mon < 0) { actor->kicks_left = 0; return; }
        restart_swing(game_data->skills.get(actor->swing_skill)->par[1], now_ms);
    }

// Zeal's next hit after one at a hostile player: FUN_0056bd10 rings by unit id over the units in reach
// (filter 0xa783, a player its owner is hostile to among them: FUN_00554200). d2d's players carry no game
// unit id to order among the monsters', so the struck player stays the target while in reach (a lone foe's
// ring gives it back); out of reach, the monsters' ring (other_target); nothing, the hits left are lost.
auto Fight::repeat_hit_player(int struck_player, std::uint32_t now_ms) -> void {
        if (actor->kicks_left <= 0) return;
        --actor->kicks_left;
        if (const Hero* struck = hero_of(struck_player); struck && may_strike(*struck) && melee_reach_to(*struck, true)) {
            actor->attack_player = struck_player;
            actor->player.dir = direction16(struck->player.x - actor->player.x, struck->player.y - actor->player.y);
        } else {
            actor->attack_player = -1;
            other_target();
            if (actor->attack_mon < 0) { actor->kicks_left = 0; return; }
        }
        restart_swing(game_data->skills.get(actor->swing_skill)->par[1], now_ms);
    }

// The swing starting over now (FUN_0056e210 -> FUN_00553b10): from (100 - keep) % of the frames played. The server
// tells no one; each client turns its own frames back (FUN_004c76d0) in the skill's cltdofunc, which plays none of the
// start's sounds again: Zeal's, Fend's and Fury's (FUN_004f4c20) the weapon's swing alone, at once, Dragon Talon's
// (FUN_004f2160) and Strafe's (FUN_004f4a30) nothing.
auto Fight::restart_swing(int keep, std::uint32_t now_ms) -> void {
        const auto played = (now_ms - actor->player.mode_ms) / 40;   // game frames into the swing
        const auto frames_kept = played * std::uint32_t(std::clamp(100 - keep, 0, 100)) / 100;   // the animation's frames kept
        const auto sounded = std::ptrdiff_t(cues.due.size());
        set_pmode(swing_mode(), now_ms);
        cues.due.erase(cues.due.begin() + sounded, cues.due.end());                              // a start's sounds
        if (const auto* skill = game_data->skills.get(actor->swing_skill); skill && skill->srvdofunc == ServerDoFunction::kRepeatedHit)
            cues.cue_on(unit_key(kSoundOnPlayer, actor->id), d2d::rules::sound_ids::kSwing[std::size_t(actor->player_combat.hit_class & 0xf)].sound, now_ms, actor->player.x, actor->player.y);
        const auto& anim = player_anim(actor->pmode);
        const auto back = anim.frames ? frames_kept * (actor->pmode_until - now_ms) / anim.frames : 0;
        actor->player.mode_ms -= back;
        actor->pmode_until -= back;
        actor->pstruck = false;
    }

// A do-2 skill's (FUN_0056f1f0) blow is the one its start built (start_swing):
// the newest record against this monster (FUN_0057d690); none, no blow. A
// landed one (the record's +4 bit 0) plays the skill's srvoverlay (+0x4e, an
// Overlay.txt row over 0) on the monster as a one-shot (FUN_00621e40):
// Concentrate's doubledamage1, Fire Claws' fire_hit. Then the resolve
// (FUN_0057d4f0) drops the pair's records (FUN_0057c9f0) and, in reach,
// lands the blow; out of reach it only drops them. Its auratargetstate
// (+0x82) on a landed record no 1.14d do-2 row has (stubs.md).
auto Fight::hit(std::uint32_t now_ms, float reach ) -> void {
        if (actor->attack_mon < 0) {
            if (actor->attack_player >= 0) hit_player(now_ms, reach);
            return;
        }
        auto& target_monster = monsters[std::size_t(actor->attack_mon)];
        const auto* skill = game_data->skills.get(actor->swing_skill);
        // FUN_005d8b10 writes the flag for any target it's given: one out of reach or no foe is a miss (FUN_0057ec10 0).
        if (skill && skill->srvdofunc == ServerDoFunction::kFrenzy) actor->frenzy_landed = false;
        std::optional<Hero::BuiltBlow> built;
        if (skill && actor->swing_skill != 0 && (skill->srvdofunc == ServerDoFunction::kResolveHit || skill->srvdofunc == ServerDoFunction::kStackingStrike)) {
            const d2d::rules::UnitKey struck{ 1, target_monster.id };
            const auto* record = actor->hit_records.find(player_key(), struck);
            if (!record) return;
            built = *record;
            actor->hit_records.drop(player_key(), struck);
            if (const int overlay = game_data->overlay_row(skill->srvoverlay); skill->srvdofunc == ServerDoFunction::kResolveHit && built->blow.hit && overlay > 0) d2d::rules::add_one_shot(target_monster.one_shots, overlay, now_ms);
        } else if (skill && actor->swing_skill != 0 && skill->srvdofunc == ServerDoFunction::kConversion) {
            // Conversion (do 79, FUN_005d0350): looks up the pre-built hit record (FUN_0057d690,
            // 0x5d03b4) without testing record->flags & 1 (hit bit). When a record exists,
            // FUN_005d02b0 tests an evil monster swaps_ai lets and rolls rand(100) < calc1 on the
            // caster's seed (0x5d0326). When that succeeds and auratargetstate is valid
            // (0x5d03d1..0x5d03f0), it jumps to 0x5d040d and skips FUN_0057d4f0 completely: zero
            // damage, no hit-record drop, caster target cleared (FUN_00620c10), existing state
            // expiry updated in place (FUN_006260b0). Otherwise it falls through to FUN_0057d4f0
            // to resolve and drop the pre-built blow.
            const d2d::rules::UnitKey struck{ 1, target_monster.id };
            if (!target_monster.alive()) return;
            const auto* record = actor->hit_records.find(player_key(), struck);
            if (!record) return;
            const int lvl = skill_level ? skill_level(skill->id) : 1;
            const bool rolled = target_monster.align == 0 && swaps_ai(*game_data, target_monster)
                                && int(actor->seed(100)) < calc(*skill, skill->calc[0], lvl);
            const bool valid_state = !skill->auratarget.empty()
                                     && (game_data->states.empty() || game_data->states.contains(skill->auratarget));
            if (rolled && valid_state) {
                const auto until = now_ms + std::uint32_t(std::max(calc(*skill, skill->auralen, lvl), 1)) * 40;
                const auto held = std::ranges::find_if(target_monster.states, [&](const Monster::SkillState& state) {
                    if (state.skill == skill->id) return true;
                    const auto* other = game_data->skills.get(state.skill);
                    return other && other->auratarget == skill->auratarget;
                });
                if (held != target_monster.states.end()) held->until = until;
                else target_monster.states.push_back({ skill->id, lvl, until });
                turn_good(target_monster, int(actor->character.stats.get(d2d::d2s::kLevel)));
                actor->attack_mon = -1;
                return;
            }
            built = *record;
            actor->hit_records.drop(player_key(), struck);
        } else if (skill && actor->swing_skill != 0 && skill->srvdofunc == ServerDoFunction::kSacrifice) {
            // Sacrifice (do 64, FUN_005ce8e0): looks up the pre-built hit record (FUN_0057d690,
            // 0x5ce934); with no record (or dead target, FUN_00553540) neither self-damage nor
            // the blow runs. Otherwise computes MulDiv(min(record->physical, target->life), calc2, 100)
            // in 256ths (0x5ce95b..0x5ce9a3) and applies it directly to the player's life (flags
            // 0x1000, reduce 0: FUN_0057c6c0 + FUN_0057cee0 at 0x5ce9bc / 0x5ce9ca) BEFORE
            // FUN_0057d4f0 resolves the target blow (0x5ce9d6).
            // Inside FUN_0057d4f0: an out-of-reach target drops the record (0x57d58b -> 0x57d678)
            // after self-damage was paid; an in-reach landed record when the player just died
            // (caster->mode == 0, 0x57d5a8) aborts without hitting the target, leeching life, or
            // dropping the record.
            const d2d::rules::UnitKey struck{ 1, target_monster.id };
            if (!target_monster.alive()) return;
            const auto* record = actor->hit_records.find(player_key(), struck);
            if (!record) return;
            const int lvl = skill_level ? skill_level(skill->id) : 1;
            const int phys_fine = record->blow.hit ? record->blow.phys_fine : 0;
            const int capped_fine = std::min(phys_fine, target_monster.life_fine());
            const int self_dmg = capped_fine > 0 ? d2d::rules::mul_div(capped_fine, calc(*skill, skill->calc[1], lvl), 100) : 0;
            if (self_dmg > 0 && !dead()) {
                auto& life = actor->character.stats.values[d2d::d2s::kLife];
                life -= self_dmg;
                if (life < 0x100) {
                    actor->struck_by = {};
                    die(now_ms);
                }
            }
            const bool in_reach = reach < 0.f ? melee_reach_to(target_monster, true)
                                              : std::hypot(target_monster.unit.x - actor->player.x, target_monster.unit.y - actor->player.y) <= reach;
            if (!in_reach) {
                actor->hit_records.drop(player_key(), struck);
                return;
            }
            if (dead()) {
                if (!record->blow.hit) actor->hit_records.drop(player_key(), struck);
                return;
            }
            built = *record;
            actor->hit_records.drop(player_key(), struck);
        }
        if (skill && actor->swing_skill != 0 && skill->srvdofunc == ServerDoFunction::kDragonTalon) {
            const d2d::rules::UnitKey struck{ 1, target_monster.id };
            if (const auto* record = actor->hit_records.find(player_key(), struck)) {
                built = *record;
                actor->hit_records.drop(player_key(), struck);
            }
        }
        // Converted while the swing was on: no foe of the player's side (FUN_00554200, as land),
        // so no blow, and no charge, Frenzy or wear off it.
        if (!target_monster.targetable() || target_monster.align == 2
            || (reach < 0.f ? !melee_reach_to(target_monster, true)
                            : std::hypot(target_monster.unit.x - actor->player.x, target_monster.unit.y - actor->player.y) > reach)) return;
        const bool charging = skill && skill->srvstfunc == ServerStartFunction::kChargeUp, finishing = finisher(skill);
        std::erase_if(actor->charges, [&](const Charge& charge) { return now_ms >= charge.until; });
        const auto target = std::size_t(actor->attack_mon);
        if (skill && actor->swing_skill != 0 && skill->srvdofunc == ServerDoFunction::kRabies) {
            const int lvl = skill_level ? skill_level(skill->id) : 1;
            const auto [bite, disease] = rabies_blows(*skill, target_of(target), monsters[target].seed);
            if (land(target, bite, true, now_ms, player_foe_id(), true)) player_thorns(target, bite);
            if (bite.hit) wear_weapon(now_ms);
            rabies_infect(int(target), d2d::rules::elem_length(game_data->skills, *skill, calc_env(), lvl), *skill, lvl, now_ms);
            if (monsters[target].alive()) static_cast<void>(land(target, disease, true, now_ms, player_foe_id()));   // sure to land
            if (!monsters[target].alive()) actor->attack_mon = -1;
            return;
        }
        auto made = built ? std::move(*built) : build_blow(target, true);
        auto& blow = made.blow;
        const auto target_view = target_of(target);
        resolve_hooks(made, target_view, int(target), now_ms);
        const auto frozen = freeze_on(target, target_view, blow, made.freeze_len);
        // Attack lets its charges go before its blow lands (FUN_0056f070: FUN_005d5220, then FUN_0057d4f0).
        // 0x56f115: its part on a unit.
        const bool released = finishing && blow.hit && actor->swing_skill == 0;
        if (released) release(target, now_ms);
        // Event 7 (land's attack_event) on the striker, hit or not, with the swing's record (hit flag 0x20): its skill
        // on attack (195, FUN_005c0470).
        if (land(target, blow, true, now_ms, player_foe_id(), true)) player_thorns(target, blow);
        stand(target, frozen, now_ms);
        if (blow.hit && charging) charge(*skill, now_ms);
        if (blow.hit && finishing && !released) release(target, now_ms);
        if (blow.hit && skill && skill->srvdofunc == ServerDoFunction::kDragonTail) dragon_tail(*skill, target, blow.phys, now_ms);
        if (skill && skill->srvdofunc == ServerDoFunction::kFrenzy) actor->frenzy_landed = blow.hit;   // FUN_005d8b10: for the next do
        if (blow.hit && skill && skill->srvdofunc == ServerDoFunction::kStackingStrike) frenzy(*skill, now_ms);   // Feral Rage / Maul stack as Frenzy
        if (blow.hit) wear_weapon(now_ms);
        if (blow.hit && skill && (skill->srvdofunc == ServerDoFunction::kChargedStrike || skill->srvdofunc == ServerDoFunction::kLightningStrike)) strike_bolts(*skill, target, now_ms);
        if (!monsters[target].alive()) actor->attack_mon = -1;
    }

// A player's swing at a hostile player (FUN_00554200: two players go to the attacker's relation bit 8):
// the skill's do runs at them as at a monster, the reach with `extra` 1 for a player (FUN_0057ec10), the
// blow built as at a monster (build_blow: the skill's element, Hunger, a finisher's charges, Talon's last
// kick reading calc4, a player's column) on rules::player_target (FUN_0057c060's 17 %, the defender's rolls
// on its own seed, its absorbs). A do-2 skill (Bash, Stun, Concentrate...), Conversion and Sacrifice take
// the record their start built at the player (start_swing: FUN_0057d690 keyed by unit type 0); Conversion
// finds no monster to turn and resolves it. The attacker leeches as on a monster (FUN_0057c420, a player
// defender's drain 100: 0x57c448) and the blow goes to the struck player's frame (Hero::player_blows,
// hurt_side), its killer this player, a knockback from where the attacker stands. What a landed hit sets
// off is the do's as at a monster: a charge-up's charge, a finisher's release at the player's spot, Dragon
// Tail's blast round them, Frenzy's stack, Impale's wear, Charged / Lightning Strike's bolts from them.
auto Fight::hit_player(std::uint32_t now_ms, float reach) -> void {
        Hero* struck = hero_of(actor->attack_player);
        const auto* skill = actor->swing_skill != 0 ? game_data->skills.get(actor->swing_skill) : nullptr;
        if (struck && skill && skill->srvdofunc == ServerDoFunction::kFrenzy) actor->frenzy_landed = false;   // as at a monster
        if (!struck || !may_strike(*struck)) { actor->attack_player = -1; return; }
        const bool in_reach = reach < 0.f ? melee_reach_to(*struck, true)
                                          : std::hypot(struck->player.x - actor->player.x, struck->player.y - actor->player.y) <= reach;
        std::optional<Hero::BuiltBlow> built;
        if (skill && (skill->srvdofunc == ServerDoFunction::kResolveHit || skill->srvdofunc == ServerDoFunction::kConversion || skill->srvdofunc == ServerDoFunction::kStackingStrike
                      || skill->srvdofunc == ServerDoFunction::kSacrifice)) {
            const d2d::rules::UnitKey key{ 0, struck->id };
            const auto* record = actor->hit_records.find(player_key(), key);
            if (!record) return;
            built = *record;
            // Sacrifice's price (FUN_005ce8e0) before the resolve: the record's physical up to the struck one's life, calc2 % of it.
            if (skill->srvdofunc == ServerDoFunction::kSacrifice) {
                const int lvl = skill_level ? skill_level(skill->id) : 1;
                const auto struck_life = struck->character.stats.values[d2d::d2s::kLife];
                const int phys_fine = built->blow.hit ? built->blow.phys_fine : 0;
                const int capped_fine = int(std::min<std::int64_t>(phys_fine, struck_life));
                const int self_dmg = capped_fine > 0 ? d2d::rules::mul_div(capped_fine, calc(*skill, skill->calc[1], lvl), 100) : 0;
                if (self_dmg > 0 && !dead()) {
                    auto& life = actor->character.stats.values[d2d::d2s::kLife];
                    life -= self_dmg;
                    if (life < 0x100) { actor->struck_by = {}; die(now_ms); }
                }
                if (in_reach && dead()) {                       // FUN_0057d4f0 0x57d5a8: a landed record waits
                    if (!built->blow.hit) actor->hit_records.drop(player_key(), key);
                    return;
                }
            }
            actor->hit_records.drop(player_key(), key);
            if (!in_reach) return;
            if (const int overlay = game_data->overlay_row(skill->srvoverlay); skill->srvdofunc == ServerDoFunction::kResolveHit && built->blow.hit && overlay > 0)
                d2d::rules::add_one_shot(struck->one_shots, overlay, now_ms);
        }
        if (skill && skill->srvdofunc == ServerDoFunction::kDragonTalon) {
            const d2d::rules::UnitKey key{ 0, struck->id };
            if (const auto* record = actor->hit_records.find(player_key(), key)) {
                built = *record;
                actor->hit_records.drop(player_key(), key);
            }
        }
        if (!in_reach) return;
        const bool charging = skill && skill->srvstfunc == ServerStartFunction::kChargeUp, finishing = finisher(skill);
        std::erase_if(actor->charges, [&](const Charge& charge) { return now_ms >= charge.until; });
        if (skill && skill->srvdofunc == ServerDoFunction::kRabies) {
            const auto [bite, disease] = rabies_blows(*skill, player_struck(*struck), struck->seed);
            if (land_on_player(*struck, bite)) wear_weapon(now_ms);
            static_cast<void>(land_on_player(*struck, disease));   // sure to land
            return;
        }
        auto made = built ? std::move(*built) : build_blow(player_struck(*struck), struck->seed, d2d::rules::knockback_calc(true, false, false));
        resolve_hooks(made, player_struck(*struck), -1, now_ms);
        const auto& blow = made.blow;
        const bool released = finishing && blow.hit && actor->swing_skill == 0;      // before the blow, as at a monster
        if (released) release(actor->charges, struck->player.x, struck->player.y, now_ms, true, actor->seed);
        if (skill && skill->srvdofunc == ServerDoFunction::kFrenzy) actor->frenzy_landed = blow.hit;   // FUN_005d8b10
        if (!land_on_player(*struck, blow)) return;
        if (charging) charge(*skill, now_ms);
        if (finishing && !released) release(actor->charges, struck->player.x, struck->player.y, now_ms, true, actor->seed);
        if (skill && skill->srvdofunc == ServerDoFunction::kDragonTail) dragon_tail(*skill, struck->player, blow.phys, now_ms);
        if (skill && skill->srvdofunc == ServerDoFunction::kStackingStrike) frenzy(*skill, now_ms);
        wear_weapon(now_ms);
        if (skill && (skill->srvdofunc == ServerDoFunction::kChargedStrike || skill->srvdofunc == ServerDoFunction::kLightningStrike))
            strike_bolts(*skill, struck->player, -2 - 2 * struck->id, now_ms);
    }

// A blow's record in the struck player's frame: its total before the clamp (`sum`, so an absorb that empties a
// physical under 0 gives it back) and the crush apart: FUN_005bffc0 takes the life itself, no part of the
// record's total or its get-hit's size.
auto Fight::taken_of(const d2d::rules::Blow& blow) -> d2d::rules::Taken {
        const int physical = std::max(blow.phys_fine, 0) >> 8;
        const std::int64_t record = (std::int64_t(blow.damage) << 8) + blow.frac - blow.crush_fine;
        const int damage = int(record >> 8);
        d2d::rules::Taken taken{ .hit = blow.hit, .blocked = blow.blocked, .damage = damage, .poison = blow.poison, .poison_ticks = blow.poison_ticks,
                                 .chill_ticks = blow.chill_ticks, .physical = physical,
                                 .elemental = blow.elemental ? std::max(damage - physical, 0) : 0, .frac = int(record & 255),
                                 .raw = blow.phys_raw_fine, .physical_fine = blow.phys_fine, .crush_fine = blow.crush_fine, .sum = blow.sum };
        // Each element field as FUN_0057c1e0 left it (player_blow, missile_blow): its roll in whole points, what it came to
        // and what the gear's absorb took (FUN_0057bf10 adds that to the record's +0x48, which FUN_0057a980 gives back).
        for (std::size_t element = 0; element < blow.elem_raw_fine.size(); ++element) {
            if (element == 3 || blow.elem_raw_fine[element] <= 0) continue;
            taken.element_raw[element] = std::max(blow.elem_raw_fine[element] >> 8, 1);
            taken.element_fine[element] = blow.elem_fine[element];
            taken.element_took[element] = blow.elem_took[element];
            taken.element_dealt[element] = std::max(blow.elem_fine[element], 0) >> 8;
        }
        return taken;
    }

// The blow, a hit or a block, goes to the struck player's frame (player_blows, hurt_side takes it); a hit
// leeches for the striker as on a monster (FUN_0057a980, FUN_0057aa00: nothing for points < 1). True: it hit.
auto Fight::land_on_player(Hero& struck, const d2d::rules::Blow& blow) -> bool {
        if (!blow.hit && !blow.blocked) return false;
        auto& landed = struck.player_blows.emplace_back(taken_of(blow), actor->id);
        if (blow.hit && blow.knockback) landed.knocked_from = std::pair{ float(actor->player.x), float(actor->player.y) };   // FUN_0057cee0's flag 8 (Smite, Charge)
        if (blow.hit) landed.stun_ticks = blow.stun_ticks;
        if (!blow.hit) return false;
        using namespace d2d::d2s;
        auto& life = actor->character.stats.values[kLife];
        auto& mana = actor->character.stats.values[kMana];
        if (blow.life > 0) life = std::min(actor->character.stats.values[kMaxLife], life + std::int64_t(blow.life));   // FUN_0057a980
        if (blow.mana > 0) mana = std::min(actor->character.stats.values[kMaxMana], mana + std::int64_t(blow.mana));   // FUN_0057aa00
        return true;
    }

// A pet's blow on a player its owner is hostile to: into their frame as a monster's (Hero::pet_hits, the pet the
// striker, their own defence in the record), with no leech for the owner: the striking unit is the pet
// (FUN_0057a980 / FUN_0057aa00 take the attacker's stats). What a melee hit raises on the pet (FUN_0057c6c0's
// domeleedamage and damagedinmelee events; a shot raises neither):
// - Blood Golem's steal (FUN_005c6530) takes nothing: a player's alignment is 2, so FUN_006259b0 isn't 0.
// - Clay Golem's item_slow (FUN_005c0310) slows a player at most 50 (0x5c034d), state 0x18 for 0x2ee frames
//   (0x5c0400) through FUN_0056e970: one already on only runs longer, its velocity cut kept, its rates anew.
// - The player's thorns come back on the pet, as on a monster that strikes them (monster_update): flat, plus
//   lightning less the pet's resistance; Thorns' % of the blow's physical a record of its own.
auto Fight::pet_hits_player(Pet& pet, Hero& struck, const d2d::rules::Blow& blow, std::uint32_t now_ms, bool melee) -> bool {
        if (!blow.hit && !blow.blocked) return false;
        const auto taken = taken_of(blow);
        auto& record = struck.pet_hits.emplace_back();
        record.fighter = struck.player_combat;
        record.take(taken, pet.monster.id);
        if (blow.hit) record.struck_by(blow.hit_class, blow.monster_crit);
        if (blow.hit && blow.knockback) record.knocked_from = std::pair{ float(pet.monster.unit.x), float(pet.monster.unit.y) };   // FUN_0057cee0's flag 8
        if (!blow.hit || !melee) return blow.hit;
        if (const int slow = d2d::rules::item_slow(pet.slow, 0, false, false, false, false); slow > 0) {
            if (now_ms >= struck.slow_until) struck.slow_speed = slow;
            struck.slow_rate = slow;
            struck.slow_until = now_ms + std::uint32_t(d2d::rules::kClaySlowFrames) * 40;
        }
        const auto& thorny = struck.player_combat;
        // The flat thorns a physical record through the pet's resistance (FUN_005bf670 -> FUN_0057c1e0: res[0]).
        const int flat_fine = thorny.thorns > 0 ? std::max(d2d::rules::resisted_fine(thorny.thorns << 8, std::max(pet.monster.target(*game_data).res[0], -100)), 0) : 0;
        const int thorns = (flat_fine >> 8) + d2d::rules::resisted(thorny.thorns_light, pet.monster.target(*game_data).res[3]);
        if (thorny.thorns > 0 || thorny.thorns_light > 0) pet_hurt(pet, thorns, now_ms, 0, false, flat_fine & 255, record_gets_hit(0x4021));   // no get-hit (FUN_0057cee0)
        // Thorns' percent (FUN_005d10c0): of the hit's physical (+8) once the player's absorbs took theirs (FUN_0057c1e0's
        // event 0xb), resisted on the pet: its blow carries the percent to the player's hurt_side.
        if (thorny.thorns_pct > 0 && !record.blows.empty()) record.blows.back().thorns_pct = thorny.thorns_pct;
        return true;
    }

auto Fight::player_struck(const Hero& struck) const -> d2d::rules::Target {
        const bool moving = struck.player.walking || struck.owner_mode == 2 || struck.owner_mode == 3;
        auto target = d2d::rules::player_target(struck.player_combat, int(struck.character.stats.get(d2d::d2s::kLevel)),
                                                struck.character.stats.values[d2d::d2s::kLife], moving, struck.owner_mode == 3);
        const auto difficulty = std::size_t(std::clamp(actor->character.header.active_difficulty(), 0, 2));
        target.life_steal_divisor = game_data->life_steal_divisor[difficulty];   // the attacker's game's (FUN_0057c420 0x57c4aa)
        target.mana_steal_divisor = game_data->mana_steal_divisor[difficulty];
        return target;
    }

auto Fight::may_strike(const Hero& struck) const -> bool {
        return &struck != actor && struck.pmode != kModeDT && struck.pmode != kModeDD && players_hostile && players_hostile(*actor, struck);
    }

// The knockback's chance by the target (rules::knockback_calc): the
// calc's column at the skill's level, Talon's 100 in calc1's place; a
// hireling target is FUN_0063ee90's class, a champion or a plain unique
// FUN_005a0180's mask 8.
auto Fight::knockback_on(const d2d::rules::Skill& skill, int lvl, std::size_t index, bool talon, d2d::rules::Rng& seed) -> bool {
        const auto target = monsters[index].target(*game_data);
        const auto boss = monsters[index].boss;
        const int column = d2d::rules::knockback_calc(target.hireling, target.boss, boss == d2d::rules::Boss::champion || boss == d2d::rules::Boss::unique);
        const int chance = talon && column == 0 ? 100 : calc(skill, skill.calc[std::size_t(column)], lvl);
        return d2d::rules::knockback_roll(chance, seed);
    }

// The swing's blow at a monster: its knockback column, then as below.
auto Fight::build_blow(std::size_t monster_index, bool stored) -> Hero::BuiltBlow {
        const auto target = monsters[monster_index].target(*game_data);
        const auto boss = monsters[monster_index].boss;
        const int column = d2d::rules::knockback_calc(target.hireling, target.boss, boss == d2d::rules::Boss::champion || boss == d2d::rules::Boss::unique);
        return build_blow(target_of(monster_index), monsters[monster_index].seed, column, stored);
    }

// FUN_0057dbf0 stores a skill's record with no event raised; FUN_0057d4f0 raises the strike events (FUN_0057c6c0 ->
// FUN_005c0c30) as it resolves in reach, so the hooks run in the order they are filed then. A record dropped before
// (out of reach, or the target converted by FUN_005d0350) draws none.
auto Fight::resolve_hooks(Hero::BuiltBlow& made, const d2d::rules::Target& target, int struck_monster, std::uint32_t now_ms) -> void {
        if (!made.striker) return;
        made.striker->hook_order = hit_hook_order(false);
        if (struck_monster >= 0) cast_in_hooks(*made.striker, std::size_t(struck_monster), false, now_ms);
        d2d::rules::strike_hooks(made.blow, *made.striker, target, int(actor->character.stats.get(d2d::d2s::kLevel)), actor->seed);
        made.striker.reset();
    }

auto Fight::talon_knocks(int column) -> bool {
        const auto* skill = game_data->skills.get(actor->swing_skill);
        if (!skill) return false;
        const int lvl = skill_level ? skill_level(skill->id) : 1;
        return d2d::rules::knockback_roll(column == 0 ? 100 : calc(*skill, skill->calc[std::size_t(column)], lvl), actor->seed);
    }

// The swing's record on `target` (FUN_0057dbf0); a `stored` one keeps its striker for resolve_hooks.
auto Fight::build_blow(const d2d::rules::Target& target, d2d::rules::Rng& struck_seed, int knock_column, bool stored) -> Hero::BuiltBlow {
        auto current_swing = swing();
        current_swing.stored = stored;
        const auto* skill = game_data->skills.get(actor->swing_skill);
        // Talon's last kick (FUN_005d5a30, param1 down to 0) rolls its knockback before the kick's own draws (FUN_005d5880).
        if (skill && skill->srvdofunc == ServerDoFunction::kDragonTalon && actor->kicks_left == 0) {
            current_swing.knockback = talon_knocks(knock_column);
        }
        actor->talon_column = knock_column;
        auto fighter = current_swing.kick ? kick_fighter() : blow_fighter(skill);
        fighter.hook_order = hit_hook_order(false);
        if (finisher(skill)) add_charges(fighter, current_swing);
        if (skill && skill->srvstfunc != ServerStartFunction::kVengeance && std::ranges::contains(std::array{ ServerDoFunction::kResolveHit, ServerDoFunction::kRepeatedHit, ServerDoFunction::kSacrifice, ServerDoFunction::kJab, ServerDoFunction::kDragonClaw,
                ServerDoFunction::kFrenzy, ServerDoFunction::kDoubleSwing, ServerDoFunction::kWhirlwind, ServerDoFunction::kCharge, ServerDoFunction::kLeapAttack,
                ServerDoFunction::kPoisonDagger, ServerDoFunction::kChargedStrike, ServerDoFunction::kLightningStrike }, skill->srvdofunc)) skill_element(fighter, *skill);
        // Hunger (do 122, FUN_005c7f10): calc1 damage %, calc2 / calc3 life /
        // mana stolen.
        if (skill && skill->srvdofunc == ServerDoFunction::kHunger) {
            const int lvl = skill_level ? skill_level(skill->id) : 1;
            current_swing.ed_pct += calc(*skill, skill->calc[0], lvl);
            fighter.life_steal += calc(*skill, skill->calc[1], lvl); fighter.mana_steal += calc(*skill, skill->calc[2], lvl);
        }
        // Its rolls on the player's seed, the block on the struck unit's (combat.md "To-hit and block").
        Hero::BuiltBlow built{ .blow = d2d::rules::player_blow(fighter, target, int(actor->character.stats.get(d2d::d2s::kLevel)), actor->seed, current_swing, nullptr, &struck_seed),
                               .freeze_len = current_swing.freeze_len };
        if (stored) built.striker = std::move(fighter);
        return built;
    }

// What Conversion (FUN_005d0350) and Mind Blast (FUN_005d7430) do once
// state 0x35 is on: alignment 2 (FUN_005543b0) in the caster's list
// (FUN_005b1900), its target and flag-8 states dropped. One above the
// caster's level comes down to it, its life in proportion (state 0x6d keeps
// its own, stats 0xb0 / 0xb1): MulDiv of the whole points by clvl / mlvl
// (FUN_00483360: ECX life, EDX clvl, mlvl on the stack; 0x5d05ed /
// 0x5d0600, 0x5d7393), back in 256ths (the part of a point dropped), life
// 1..max; d2d applies a minimum of one whole point during Conversion.
auto Fight::turn_good(Monster& turned, int caster_level) -> void {
        turned.align = 2; turned.set_kind = 0; turned.chase = -1;
        leave_party(monsters, turned);              // FUN_0056e580 (Conversion 0x5d04e4, Mind Blast 0x5d74ee)
        turned.pet_serial = ++actor->list_serial;   // FUN_005b1900: the caster's newest in its list
        if (turned.stats.level > caster_level && turned.own_level == 0) {
            turned.own_level = turned.stats.level; turned.own_max_life = turned.stats.hit_points;
            turned.own_max_life_frac = turned.max_life_frac;
            turned.stats.hit_points = std::max(d2d::rules::mul_div(turned.max_life_fine() >> 8, caster_level, turned.own_level), 1);
            turned.hit_points = std::clamp(d2d::rules::mul_div(turned.hit_points - (turned.life_frac > 0), caster_level, turned.own_level), 1, turned.stats.hit_points);
            turned.max_life_frac = turned.life_frac = 0;
            turned.stats.level = caster_level;
        }
    }

// Charged Strike (do 11, FUN_005db850): calc1 of its missile from the
// monster struck, on away from the player (to twice its spot less the
// player's), each wandering as Charged Bolt's (FUN_005c9290); the client's own do 19 (FUN_004f48f0) sends the same.

// Lightning Strike (do 14, FUN_005dbe50): from the unit struck at
// another within calc1 subtiles (FUN_0056bd10), a hostile player too, carrying calc2 hops
// (Chain Lightning's hit 12).
auto Fight::strike_bolts(const d2d::rules::Skill& skill, std::size_t monster_index, std::uint32_t now_ms) -> void {
        strike_bolts(skill, monsters[monster_index].unit, int(monster_index), now_ms);
    }

auto Fight::strike_bolts(const d2d::rules::Skill& skill, const UnitState& centre, int struck_key, std::uint32_t now_ms) -> void {
        const auto found = game_data->missiles.find(skill.srvmissilea);
        if (found == game_data->missiles.end()) return;
        const int lvl = skill_level ? skill_level(skill.id) : 1;
        const auto x = centre.x, y = centre.y;
        if (skill.srvdofunc == ServerDoFunction::kChargedStrike) {
            // Charged Bolt's (flags 0x21, FUN_005c9290 with each one's index) at the
            // subtile twice the struck unit's less the player's.
            const auto subtile = [](float cells) { return int(std::floor(cells * 5)); };
            const float to_x = (float(2 * subtile(x) - subtile(actor->player.x)) + 0.5f) / 5, to_y = (float(2 * subtile(y) - subtile(actor->player.y)) + 0.5f) / 5;
            for (int k = 0; k < calc(skill, skill.calc[0], lvl); ++k) {
                auto& bolt = launch(found->second, skill, lvl, x, y, to_x - x, to_y - y, found->second.range + found->second.lev_range * lvl, now_ms);
                bolt.aim_at = { to_x, to_y }; bolt.bolt = k;
                bolt.struck->push_back(struck_key);
            }
            return;
        }
        // The bolt's unit is a ring pick from the struck one's id (rules::ring_pick, 0x5dbeb8: flags 3 | 0xa783): the
        // lowest id above it, else the lowest of all, the struck one itself with no other about.
        // 0x4f4d90: the client's Lightning Strike.
        const int reach = calc(skill, skill.calc[0], lvl), at_x = x.subtile(), at_y = y.subtile();
        std::vector<int> ids;
        std::vector<const UnitState*> units;
        for (const auto& monster : monsters)
            if (reach > 0 && monster.targetable() && d2d::rules::area_reach(monster.unit.x.subtile() - at_x, monster.unit.y.subtile() - at_y, reach)
                && filter_takes(0xa783, monster, actor->player.x, actor->player.y, monster.align == 2)) {
                ids.push_back(monster.id); units.push_back(&monster.unit);
            }
        // FUN_0056bd10 walks units, not monsters alone: a player hostile to the striker (may_strike) is one too.
        for (const Hero* other : heroes)
            if (reach > 0 && may_strike(*other) && d2d::rules::area_reach(other->player.x.subtile() - at_x, other->player.y.subtile() - at_y, reach)) {
                ids.push_back(other->id); units.push_back(&other->player);
            }
        const int struck_id = struck_key <= -2 ? (-2 - struck_key) / 2 : struck_key >= 0 ? monsters[std::size_t(struck_key)].id : -1;
        const int picked = d2d::rules::ring_pick(ids, struck_id);
        if (picked < 0) return;
        const auto& best = *units[std::size_t(std::ranges::find(ids, picked) - ids.begin())];
        const bool still = best.x.subtile() == at_x && best.y.subtile() == at_y;      // its own subtile: FUN_0059fa30 aims a subtile on
        launch(found->second, skill, lvl, x, y, still ? 0.2f : best.x - x, still ? 0.2f : best.y - y, found->second.range, now_ms).hops = calc(skill, skill.calc[1], lvl);
    }

// Corpse i goes up (Corpse Explosion, Death Sentry's 'mon death
// sentry'): rules::corpse_blast_fine, calc3 % of it fire and the rest
// physical, on what its aurafilter takes within half the aurarange.

// `fire_pierce`: the caster's (FUN_0057c6c0), 0 for a pet's.
auto Fight::corpse_blast(const d2d::rules::Skill& skill, int lvl, std::size_t corpse_index, int caster_level, int fire_pierce, std::uint32_t now_ms) -> void {
        auto& corpse = monsters[corpse_index];
        corpse.corpse_used = true;
        const int life_fine = d2d::rules::corpse_life_fine(game_data->monsters, corpse.type, corpse.difficulty, corpse.stats.level);
        int fine = d2d::rules::corpse_blast_fine(life_fine, calc(skill, skill.calc[0], lvl), calc(skill, skill.calc[1], lvl), corpse.seed, corpse.stats.level, caster_level);
        // calc3 % of it to the skill's EType (fire in 1.14d's rows), the rest physical; the walk's radius and the
        // physical's reach (rules::corpse_blast_split, corpse_blast_reach).
        int element_fine = 0;
        std::tie(fine, element_fine) = d2d::rules::corpse_blast_split(fine, calc(skill, skill.calc[2], lvl), skill.etype == 0);
        const auto [walk, phys_reach] = d2d::rules::corpse_blast_reach(calc(skill, skill.aurarange, lvl));
        if (walk <= 0) return;
        const int corpse_x = int(std::floor(corpse.unit.x * 5)), corpse_y = int(std::floor(corpse.unit.y * 5));
        for (std::size_t j = 0; j < monsters.size(); ++j) {
            if (j == corpse_index || !monsters[j].targetable() || monsters[j].align == 2) continue;
            const int off_x = int(std::floor(monsters[j].unit.x * 5)) - corpse_x, off_y = int(std::floor(monsters[j].unit.y * 5)) - corpse_y;
            const int apart = off_x * off_x + off_y * off_y;
            if (apart > walk * walk || !filter_takes(skill.aura_filter, monsters[j], corpse.unit.x, corpse.unit.y, monsters[j].align == 2)) continue;
            const auto target = target_of(j);
            const int got = (apart <= phys_reach * phys_reach ? d2d::rules::resisted_fine(fine, target.res[0]) : 0)
                            + d2d::rules::resisted_fine(element_fine, target.res[2] < 100 ? std::max(target.res[2] - fire_pierce, -100) : target.res[2]);
            d2d::rules::Blow blow{ .hit = true };
            blow.damage = got >> 8;
            blow.frac = got & 255;
            blow.elemental = element_fine > 0;
            land(j, blow, true, now_ms, player_foe_id());
        }
    }

// Skills that act where they're cast, with no missile of their own:
// Psychic Hammer (do 33, FUN_005d3140: the skill's damage on the
// monster, knocked back at calc1 % — calc2 for champions and uniques,
// calc3 for bosses, calc4 for hirelings: knockback_on), Mind Blast (51, FUN_005d76e0: the skill's physical
// and stun within aurarange of the point, or a conversion instead),
// Static Field (20, FUN_005c9800 -> FUN_005c96a0: calc1 % of each monster's life within
// aurarange of the caster, as lightning), Corpse Explosion (55,
// FUN_005c4df0: corpse_blast), Poison Explosion (63,
// FUN_005c5e60: srvmissilea's 8 clouds out from a corpse), Teleport (27,
// FUN_005ca360: to the point, where it's open; not in town).

// Static Field's walk takes its aurafilter (0x8783) from the
// caster: a clear line (0x200), out of town.
// Its record's result flags are 0x4001 (0x5c97d2): no knockback (8) and no
// get-hit (4); FUN_0057cee0's monster branch takes 0x4000 to event 4 alone.
// Its walk's 0x1 would take an enemy player too (FUN_0056b3e0 type 0): no
// player is another's enemy in d2d's games.
auto Fight::spot_skill(const d2d::rules::Skill& skill) -> bool {
        return std::ranges::contains(std::array{ ServerDoFunction::kPsychicHammer, ServerDoFunction::kMindBlast, ServerDoFunction::kStaticField, ServerDoFunction::kCorpseExplosion,
            ServerDoFunction::kPoisonExplosion, ServerDoFunction::kTeleport, ServerDoFunction::kCurse, ServerDoFunction::kStateAroundCaster,
            ServerDoFunction::kConfuse, ServerDoFunction::kAttract, ServerDoFunction::kTaunt, ServerDoFunction::kFindPotion,
            ServerDoFunction::kFindItem, ServerDoFunction::kLeap, ServerDoFunction::kTelekinesis, ServerDoFunction::kDragonFlight,
            ServerDoFunction::kDoubleThrow, ServerDoFunction::kThrow, ServerDoFunction::kLeftHandThrow }, skill.srvdofunc);
    }

auto Fight::player_caster(int skill) const -> Caster {
        return { actor->player.x, actor->player.y, skill_level ? skill_level(skill) : 1, actor->attack_mon, actor->cast_x, actor->cast_y, false };
    }

auto Fight::striker_seed(int striker) -> d2d::rules::Rng& {
        if (striker == merc_foe_id() && actor->merc) return actor->merc->seed;
        for (auto& pet : actor->pets)
            if (pet.monster.id == striker) return pet.monster.seed;
        if (const int found = monster_index(striker); found >= 0) return monsters[std::size_t(found)].seed;
        return actor->seed;
    }

auto Fight::caster_seed(const Caster& caster) -> d2d::rules::Rng& {
        if (caster.merc && actor->merc) return actor->merc->seed;
        if (caster.pet)
            for (auto& pet : actor->pets)
                if (pet.monster.id == caster.unit_id) return pet.monster.seed;
        return actor->seed;
    }

// A spot skill's own damage is its record (FUN_0057e240: FUN_0056e170's physical and
// FUN_0056e0c0's element, each min + rand(max - min) on the caster's seed), as are its
// other rolls here (a knockback, Mind Blast's conversion).
auto Fight::spot(const d2d::rules::Skill& skill, std::uint32_t now_ms, const Caster& caster) -> void {
        const int lvl = caster.level;
        auto& seed = caster_seed(caster);
        const auto env = calc_env();
        const auto damage = d2d::rules::missile_damage(game_data->skills, skill, env, lvl);
        // The area walks (FUN_0056e780: the curses, Confuse, Attract; FUN_0056b7e0 round a unit: Mind Blast, the states
        // round the caster): each unit's subtile against the centre's, rules::area_reach (tools/emu/area_walk.py).
        // FUN_0056b7e0 (`round_unit`) walks nothing for a radius <= 0 (0x56b80d); FUN_0056e780 takes the centre's subtile.
        auto within = [&](float x, float y, int radius, auto&& each, bool round_unit = false) {
            if (round_unit && radius <= 0) return;
            const int centre_x = int(std::floor(x * 5)), centre_y = int(std::floor(y * 5));
            for (std::size_t j = 0; j < monsters.size(); ++j)
                if (monsters[j].targetable() && d2d::rules::area_reach(monsters[j].unit.x.subtile() - centre_x, monsters[j].unit.y.subtile() - centre_y, radius)) each(j);
        };
        switch (skill.srvdofunc) {
            // 0x4f2010, 0x4f2060: the client's start and do.
            case ServerDoFunction::kPsychicHammer:
                // FUN_005d3140 asks FUN_005d30f0 first (0x5d318a): the unit cast at found (FUN_00553540), neither its
                // room nor the caster's in town (FUN_0061ab00), and a player or monster (type < 2). d2d's caster is
                // out of town already (the cast's InTown test) and the units it casts at are monsters. A corpse cast at
                // (dead as the action frame comes) still takes both rolls on the caster's seed; the damage
                // (FUN_0057c6c0) then stops at its dead test (FUN_005541b0) before any effect.
                if (caster.target >= 0) {
                    const auto monster_index = std::size_t(caster.target);
                    auto blow = d2d::rules::missile_blow(damage, target_of(monster_index), pierce(), seed);   // FUN_005d3140: the record, then
                    blow.knockback = knockback_on(skill, lvl, monster_index, false, seed);                       // the knockback (0x5d327d)
                    if (monsters[monster_index].alive()) land(monster_index, blow, true, now_ms, striker_of(caster));
                }
                break;
            case ServerDoFunction::kMindBlast: {
                // FUN_005d76e0 -> FUN_005d7680 on each unit of the walk: first
                // FUN_005d7430's conversion. A monster no one owns, not a
                // hireling, evil (FUN_006259b0) and one swaps_ai lets (FUN_0056e2f0
                // EDX 0xb) turns when rand(100) on the caster's seed (0x5d745a) is at most
                // dm(Param5, Param6) (FUN_00645c10: 15..40; FUN_005d72b0's
                // SETLE), for Param3 + rand(Param4) frames (150 + rand(100),
                // 0x5d7457); a 0x35 already on it only takes the new end
                // (FUN_006260b0). The level it comes down to is the caster's
                // stat 0xc (a Shadow's own). A turned one takes no blow.
                // The 0x35 node is Conversion's row here (its auratargetstate).
                // The record is rolled once, before the walk (FUN_0056e170, FUN_0056e0c0 at 0x5d777d), and each unit
                // struck takes a copy of it with the row's ResultFlags, knockback (8) among them
                // (tools/emu/mind_blast_cast.py).
                d2d::rules::MissileRoll roll;
                if (damage.phys_hi > 0) roll.phys = damage.phys_lo + seed(damage.phys_hi - damage.phys_lo);
                if (damage.etype >= 0 && damage.etype <= 4 && damage.ehi > 0) roll.element = d2d::rules::aura_element_roll(damage.elo, damage.ehi, seed);
                const d2d::rules::Blow record{ .hit = true, .knockback = (skill.result_flags & 8) != 0 };
                const int chance = d2d::rules::calc_dm(skill.par[4], skill.par[5], lvl);
                const auto conversion = game_data->skills.by_name.find("Conversion");
                int caster_level = int(actor->character.stats.get(d2d::d2s::kLevel));
                for (const auto& pet : actor->pets)
                    if (caster.pet && pet.monster.id == caster.unit_id) caster_level = pet.monster.stats.level;
                within(caster.to_x, caster.to_y, calc(skill, skill.aurarange, lvl), [&](std::size_t monster_index) {
                    auto& struck = monsters[monster_index];
                    if (conversion != game_data->skills.by_name.end() && struck.align == 0 && swaps_ai(*game_data, struck) && int(seed(100)) <= chance) {
                        const auto until = now_ms + std::uint32_t(std::max(skill.par[2] + int(seed(std::max(skill.par[3], 1))), 1)) * 40;
                        if (auto held = std::ranges::find(struck.states, conversion->second, &Monster::SkillState::skill); held != struck.states.end()) held->until = until;
                        else struck.states.push_back({ conversion->second, lvl, until });
                        turn_good(struck, caster_level);
                        return;
                    }
                    land(monster_index, d2d::rules::missile_blow(damage, target_of(monster_index), pierce(), seed, record, &roll), true, now_ms, striker_of(caster));
                }, true);                                          // FUN_005d76e0 -> FUN_0056b7e0
                break;
            }
            case ServerDoFunction::kStaticField: {
                // FUN_005c9800: calc1 %, calc2 the least (256ths), the floor
                // only in an expansion game; FUN_005c96a0 on each unit, its
                // record through FUN_0057c6c0 with the attacker's pierce.
                // Its walk (FUN_0056b7e0, the caster in EDX, x = y = 0: the
                // caster's spot) takes Skills.txt's aurafilter (+0x50, 0x8783):
                // a monster behind a wall (0x200, mask 4) isn't struck.
                const int pct = calc(skill, skill.calc[0], lvl), low = calc(skill, skill.calc[1], lvl);
                const int floor_pct = actor->character.header.expansion() ? game_data->static_field_min[std::size_t(std::clamp(game_difficulty, 0, 2))] : 0;
                const int ltng_pierce = pierce()[1];
                // The walk takes each unit by its whole subtile (rules::area_reach) and none for a radius <= 0 (0x56b80d).
                const int radius = calc(skill, skill.aurarange, lvl);
                const int centre_x = int(std::floor(caster.x * 5)), centre_y = int(std::floor(caster.y * 5));
                for (std::size_t monster_index = 0; radius > 0 && monster_index < monsters.size(); ++monster_index) {
                    const auto& struck = monsters[monster_index];
                    if (!d2d::rules::area_reach(struck.unit.x.subtile() - centre_x, struck.unit.y.subtile() - centre_y, radius)
                        || !filter_takes(skill.aura_filter, struck, caster.x, caster.y, struck.align == 2)) continue;
                    const int res = target_of(monster_index).res[3];
                    const int fine = d2d::rules::static_field_fine(struck.life_fine(), struck.max_life_fine(), pct, low, floor_pct, res);
                    if (fine < 0) continue;
                    const int got = d2d::rules::resisted_fine(fine, res < 100 ? std::max(res - ltng_pierce, -100) : res);
                    d2d::rules::Blow blow{ .hit = true };
                    blow.damage = got >> 8;
                    blow.frac = got & 255;
                    blow.elemental = got > 0;
                    blow.no_get_hit = true; blow.soft = true;                  // result flags 0x4001 (0x5c97d2)
                    land(monster_index, blow, true, now_ms, striker_of(caster));
                }
                break;
            }
            case ServerDoFunction::kCorpseExplosion: case ServerDoFunction::kPoisonExplosion: {
                // FUN_00553540: the cast's target unit; a cast with no corpse as its target searches the cast point.
                const int targeted = actor->attack_mon;
                const bool on_corpse = targeted >= 0 && std::size_t(targeted) < monsters.size()
                                    && monsters[std::size_t(targeted)].usable_corpse() && corpse_takes(skill.srvstfunc, monsters[std::size_t(targeted)]);
                const int corpse_index = on_corpse ? targeted : corpse_near(actor->cast_x, actor->cast_y, skill.srvstfunc);
                if (corpse_index < 0) break;
                auto& corpse = monsters[std::size_t(corpse_index)];
                corpse.corpse_used = true;
                if (skill.srvdofunc == ServerDoFunction::kPoisonExplosion) {
                    // FUN_005c5e60: FUN_005a9370(corpse, srvmissilea, .., odd 0, even 2, life 0): the 8 even ways from
                    // the corpse at srvmissilea's Param1 << 7 (tools/emu/poison_explosion.py).
                    if (const auto found = game_data->missiles.find(skill.srvmissilea); found != game_data->missiles.end())
                        ring(found->second, skill, lvl, corpse.unit.x, corpse.unit.y, 0, 2, found->second.range + found->second.lev_range * lvl, now_ms);
                    break;
                }
                corpse_blast(skill, lvl, std::size_t(corpse_index), int(actor->character.stats.get(d2d::d2s::kLevel)), pierce()[0], now_ms);
                break;
            }
            case ServerDoFunction::kTeleport: case ServerDoFunction::kLeap: case ServerDoFunction::kDragonFlight: {
                // Teleport; Dragon Flight (start 12, FUN_005c9030: a target
                // within aurarange, out of town; do 52, FUN_005d7850: the
                // flight to the free spot nearest it at once, FUN_00554ea0,
                // then the kick). The level's Teleport (Levels.txt, read by do
                // 52 through FUN_0061db70): 0 none, 2 only in a clear line
                // (FUN_006229f0, 0x804). Leap (start 40, FUN_005d9d50; do 77,
                // FUN_005da370): the point pulled back to aurarange subtiles
                // (FUN_005d9a10), a free spot (mask 0x1c09) reached in a line,
                // state 0x12; it flies there (path type 9 at the class's run
                // velocity, FUN_005d9f70), lands (FUN_005da120) and knocks back
                // every monster within calc1 subtiles (result 9, FUN_0056bad0):
                // Fight::leap. Leap's clear line is FUN_0064e260's from the
                // caster's subtile (mask 0x804, no sizes); Teleport 2's is
                // FUN_006229f0's: FUN_00622920 with the caster's size
                // (FUN_00620510: a player's 2) and 2 at the point (0x622a80).
                float target_x = actor->cast_x, target_y = actor->cast_y;
                const int tgt = actor->attack_mon >= 0 && monsters[std::size_t(actor->attack_mon)].alive() ? actor->attack_mon : -1;
                const int from_x = int(std::floor(actor->player.x * 5)), from_y = int(std::floor(actor->player.y * 5));
                const auto wall = [&](int at_x, int at_y) { return level->blocked((float(at_x) + 0.5f) / 5, (float(at_y) + 0.5f) / 5, 0x804); };
                const auto clear_line = [&](float to_x, float to_y) {
                    return !d2d::rules::sight_blocked(from_x, from_y, 2, int(std::floor(to_x * 5)), int(std::floor(to_y * 5)), 2, wall);
                };
                // The kick (FUN_005d7850's odd branch): at the unit's target wherever it stands, its to-hit
                // FUN_006449f0 + stat 0x145, then its charges released, hit or not (FUN_005d5220).
                const auto dragon_kick = [&] {
                    auto flight_swing = skill_swing(skill, lvl, env, true);
                    flight_swing.ar_pct += progressive_tohit();
                    auto kicker = kick_fighter();
                    kicker.hook_order = hit_hook_order(false);
                    cast_in_hooks(kicker, std::size_t(tgt), false, now_ms);
                    const auto kick = d2d::rules::player_blow(kicker, target_of(std::size_t(tgt)), int(actor->character.stats.get(d2d::d2s::kLevel)), actor->seed, flight_swing,
                                                              nullptr, &monsters[std::size_t(tgt)].seed);
                    if (land(std::size_t(tgt), kick, true, now_ms, striker_of(caster))) player_thorns(std::size_t(tgt), kick);   // a melee blow like any kick
                    release(std::size_t(tgt), now_ms);
                };
                if (skill.srvdofunc == ServerDoFunction::kDragonFlight) {
                    // The flight goes to the target while it exists (FUN_00553490 drops only a freed unit), a corpse too.
                    // FUN_00553490 re-finds the path's target (FUN_00648bf0) by its type and id (FUN_00648bb0).
                    const int there = actor->attack_mon >= 0 && !monsters[std::size_t(actor->attack_mon)].gone ? actor->attack_mon : -1;
                    if (there < 0) break;
                    if (!(flight_part & 1)) { if (tgt >= 0) dragon_kick(); break; }
                    // No range here: the start's (cast_missile, FUN_005c9030) is the only one; the flight goes
                    // wherever the target has gone since (FUN_0056d2c0, then FUN_00554ea0 at 0x5d7928).
                    const auto& target = monsters[std::size_t(there)];
                    const float dx = actor->player.x - target.unit.x, dy = actor->player.y - target.unit.y, distance = std::max(std::hypot(dx, dy), 0.01f);
                    target_x = target.unit.x + dx / distance * 0.8f; target_y = target.unit.y + dy / distance * 0.8f;
                }
                if (skill.srvdofunc == ServerDoFunction::kLeap) {
                    if (in_town(level)) break;
                    if (!actor->landing_held) {                      // no start of its own (a swing for show)
                        const auto spot = leap_spot(skill, lvl, target_x, target_y);
                        if (!spot) break;
                        hold_landing(*spot);
                    }
                    target_x = actor->landing_mark.x; target_y = actor->landing_mark.y;
                    const float speed = cells_per_sec(float(game_data->run_velocity[std::size_t(std::max(actor->character.character_class, 0))]));
                    const auto flight = std::uint32_t(std::hypot(target_x - actor->player.x, target_y - actor->player.y) / std::max(speed, 0.1f) * 1000);
                    actor->leap = Leap{ actor->player.x, actor->player.y, target_x, target_y, now_ms, now_ms + flight, skill.id, lvl };
                    actor->player.path.clear(); actor->player.walking = false;
                    break;
                }
                const bool teleporting = skill.srvdofunc == ServerDoFunction::kTeleport;
                if (in_town(level) || (!teleporting && level->unit_blocked(target_x, target_y)) || level->teleport == 0 || (level->teleport == 2 && !clear_line(target_x, target_y))) break;
                // Teleport (do 27, FUN_005ca360 -> FUN_00554ea0 -> FUN_00463740): only a point in the caster's room or its near list.
                if (teleporting) {
                    const int sub_x = level->world_x * 5 + int(std::floor(target_x * 5)), sub_y = level->world_y * 5 + int(std::floor(target_y * 5));
                    const auto rects = missile_rooms(*game_data, *level, actor->player.x, actor->player.y, &spawning);
                    if (!std::ranges::any_of(rects, [&](const std::array<int, 4>& rect) {
                            return sub_x >= rect[0] && sub_y >= rect[1] && sub_x < rect[0] + rect[2] && sub_y < rect[1] + rect[3]; })) break;
                    // Then the nearest free spot to it in a room (FUN_0064e7b0), the point itself when it is free.
                    const int spot_x = int(std::floor(target_x * 5)), spot_y = int(std::floor(target_y * 5));
                    const auto spot = room_warp_spot(*game_data, *level, spot_x, spot_y, &spawning);
                    if (!spot) break;
                    if (*spot != std::pair{ spot_x, spot_y }) { target_x = (float(spot->first) + 0.5f) / 5; target_y = (float(spot->second) + 0.5f) / 5; }
                }
                actor->player.x = target_x; actor->player.y = target_y;
                actor->player.path.clear(); actor->player.walking = false;
                actor->player.goal_x = target_x; actor->player.goal_y = target_y;
                actor->reassigned = true;                                           // FUN_00554ea0's 0x10000: the client's 0x15
                if (skill.srvdofunc == ServerDoFunction::kDragonFlight && (flight_part & 2) && tgt >= 0) dragon_kick();   // with no sequence: both at once
                break;
            }
            // Telekinesis (do 21, FUN_005c98f0): the knockback first, seed % 100 < Param2 (FUN_004efc20),
            // then the record, on the monster. A corpse cast at (dead as the action frame comes) still takes
            // both rolls on the caster's seed: the do asks only that it's hostile (0x5c998b), which a converted one isn't.
            case ServerDoFunction::kTelekinesis:
                if (actor->attack_mon >= 0 && !monsters[std::size_t(actor->attack_mon)].gone && monsters[std::size_t(actor->attack_mon)].align != 2) {
                    const auto monster_index = std::size_t(actor->attack_mon);
                    const bool knockback = int(seed(100)) < skill.par[1];
                    auto blow = d2d::rules::missile_blow(damage, target_of(monster_index), pierce(), seed);
                    blow.knockback = knockback;
                    if (monsters[monster_index].alive()) land(monster_index, blow, true, now_ms, striker_of(caster));
                }
                break;
            // Curses (do 30, FUN_005c37c0; 61 Confuse, FUN_005c3f20): the
            // auratargetstate on every monster within aurarange of the point
            // for auralen frames (FUN_0056e780), one curse at a time. Inner
            // Sight / Slow Missiles (do 6, FUN_005db1c0) round the caster;
            // Attract (59, FUN_005c3b90) and Taunt (71, FUN_005d8570) on the
            // monster.
            // Confuse (FUN_005c3de0) takes evil monsters only, makes them
            // neutral (FUN_005543b0, list 9) and, with SwitchAI (FUN_00573090),
            // sets their target to kind 3 until its end (event 10). Attract
            // makes its evil monster neutral, and each evil one within
            // aurarange of it (FUN_0056e780, FUN_0056d2c0: the caster's
            // target; callback 0x5c3b30) gets that monster as its kind 2
            // target until the same end.
            // The length is auralen; Confuse, Attract (FUN_005c3bcc) and the
            // curses whose state is dimvision (23) or terror (56)
            // (FUN_005c3400) divide it by DifficultyLevels AiCurseDivisor
            // (FUN_005c37a0, +0x1c).
            // Dim Vision and Terror (FUN_005c35c0 with FUN_005c3400's flag)
            // land only on a monster swaps_ai lets, not neutral
            // (FUN_006259b0), and put it on special AI 10 / 11
            // (FUN_005c34b0); their end toggles it back (FUN_005c3370).
            case ServerDoFunction::kCurse: case ServerDoFunction::kConfuse: case ServerDoFunction::kStateAroundCaster: case ServerDoFunction::kAttract: case ServerDoFunction::kTaunt: {
                int length = calc(skill, skill.auralen, lvl);
                if (const int divisor = game_data->curse_divisor[std::size_t(std::clamp(game_difficulty, 0, 2))];
                    divisor != 0 && (skill.srvdofunc == ServerDoFunction::kConfuse || skill.srvdofunc == ServerDoFunction::kAttract
                                     || (skill.srvdofunc == ServerDoFunction::kCurse && (skill.auratarget == "dimvision" || skill.auratarget == "terror"))))
                    length /= divisor;
                const std::uint32_t until = now_ms + std::uint32_t(std::max(length, 25)) * 40;
                const auto set = [&](Monster& monster, int kind, int id) {
                    if (const auto* type_info = mon_type_at(*game_data, monster.type); type_info && type_info->switch_ai) monster.set_kind = kind, monster.set_id = id, monster.set_until = until;
                };
                // FUN_005c34b0 after a put with the record's +8 (do 30's dimvision / terror, FUN_005c3400; Taunt's always,
                // 0x5d8655): the special AI by the skill's state, 0x17 dimvision 10, 0x38 terror 11, 0x1b taunt 12.
                const bool by_state = skill.srvdofunc == ServerDoFunction::kTaunt
                                      || (skill.srvdofunc == ServerDoFunction::kCurse && (skill.auratarget == "dimvision" || skill.auratarget == "terror"));
                const int special = !by_state ? 0 : skill.auratarget == "dimvision" ? 10 : skill.auratarget == "terror" ? 11 : skill.auratarget == "taunt" ? 12 : 0;
                auto put = [&](std::size_t monster_index) {
                    auto& monster = monsters[monster_index];
                    // FUN_005c35c0 -> FUN_005c3420 (curses and Taunt): requires MonStats2 mWL (can_walk), not Possessed (bit 0x20), targetable, alive, hostile (not converted).
                    if ((skill.srvdofunc == ServerDoFunction::kCurse || skill.srvdofunc == ServerDoFunction::kTaunt)
                        && (!curse_takes(*game_data, monster) || monster.align == 2)) return;
                    // Taunt (FUN_005d8510 -> FUN_0056e2f0(0xc), FUN_005c35c0): not neutral and swaps_ai lets.
                    if (skill.srvdofunc == ServerDoFunction::kTaunt && (monster.align == 1 || !swaps_ai(*game_data, monster))) return;
                    // Confuse (FUN_005c3d50): evil, hostile, alive, and FUN_0056e2f0's test.
                    if (skill.srvdofunc == ServerDoFunction::kConfuse && (monster.align || !monster.alive() || !swaps_ai(*game_data, monster))) return;
                    if (special && (monster.align == 1 || !swaps_ai(*game_data, monster))) return;
                    // Do 6's walk (FUN_0056b7e0) takes what its aurafilter does (FUN_0056b3e0; enemies only, so no
                    // converted monster) and passes MonStats noAura by. The player, the merc (Inner Sight) alike.
                    if (skill.srvdofunc == ServerDoFunction::kStateAroundCaster) {
                        const auto* type_info = mon_type_at(*game_data, monster.type);
                        if (!aura_takes(skill, monster, caster.x, caster.y, monster.align == 2) || (type_info && type_info->no_aura)) return;
                    }
                    if (!put_state(*game_data, monster, { skill.id, lvl, until, special != 0 }, now_ms)) return;
                    if (special) ai_toggle(*game_data, monster, special);
                    if (skill.srvdofunc == ServerDoFunction::kConfuse) { monster.align = 1; set(monster, 3, 0); }
                };
                if (skill.srvdofunc == ServerDoFunction::kTaunt) {
                    // Taunt (FUN_005d8570): the unit cast at (FUN_00553540) when FUN_005d8510 takes it (a
                    // monster whose think swaps_ai lets, alive, no player's) and it's an enemy (FUN_00554200,
                    // 0x5d85cf..0x5d85f3); else the nearest within 20 subtiles of the caster (FUN_0056bbc0(..,
                    // 0x14, FUN_005d8510) at 0x5d8601): FUN_0056b7e0's walk (dx^2 + dy^2 <= 400 on whole
                    // subtiles, filter 0x8783) whose LAB_0056bb20 keeps a unit FUN_005d8510 takes when it's
                    // strictly nearer (0x56bba0), so the first of equals in the walk's order: the caster's
                    // room's near list, each room's units newest first. None: nothing.
                    constexpr int kTauntReach = 20;
                    constexpr std::uint32_t kTauntFilter = 0x8783;
                    const auto taunt_takes = [&](const Monster& monster) { return monster.alive() && swaps_ai(*game_data, monster); };
                    int taunted = -1;
                    if (caster.target >= 0 && std::size_t(caster.target) < monsters.size())
                        if (const auto& clicked = monsters[std::size_t(caster.target)]; taunt_takes(clicked) && !d2d::rules::friends(2, clicked.align))
                            taunted = caster.target;
                    if (taunted < 0 && level) {
                        std::vector<int> rooms;
                        for (const auto& [room_level, near_room] : near_rooms(*game_data, *level, caster.x, caster.y))
                            if (room_level == level) rooms.push_back(near_room);
                        restamp();                                   // the lists as they stand now (FUN_0064c2c0 re-files a unit as it changes rooms)
                        std::vector<d2d::rules::RoomUnit> units;
                        units.reserve(monsters.size());
                        for (const auto& monster : monsters) units.push_back({ room_of(*level, monster.unit.x, monster.unit.y), monster.targetable(), monster.unit.room_stamp });
                        const int from_x = int(std::floor(caster.x * 5)), from_y = int(std::floor(caster.y * 5));
                        int best = 0x7fffffff;
                        for (const int index : d2d::rules::room_order(units, rooms)) {
                            const auto& monster = monsters[std::size_t(index)];
                            const int off_x = monster.unit.x.subtile() - from_x, off_y = monster.unit.y.subtile() - from_y;
                            if (!d2d::rules::area_reach(off_x, off_y, kTauntReach) || off_x * off_x + off_y * off_y >= best
                                || !filter_takes(kTauntFilter, monster, caster.x, caster.y, monster.align == 2) || !taunt_takes(monster))
                                continue;
                            best = off_x * off_x + off_y * off_y;
                            taunted = index;
                        }
                    }
                    // The put (FUN_005c35c0, 0x5d86e8, its return unread), then FUN_005dd330(taunted, 0) at
                    // 0x5d8718 clears its leader put or not: a neutral one is picked (FUN_005d8510 reads no
                    // alignment; FUN_00554200 and 0x8783's 0x8000 take it) and its put refused (0x5c35e4).
                    // Then, put or not, its think events dropped and one filed next frame (FUN_00540e60(unit, 2, 0) at
                    // 0x5d8728, FUN_005417d0(unit, 2, frame + 1) at 0x5d8741), and the caster its path target
                    // (FUN_00620c10 -> FUN_00648b90 at 0x5d874b): the unit special AI 12's think (FUN_005e8340) goes for.
                    if (taunted >= 0) {
                        auto& picked = monsters[std::size_t(taunted)];
                        picked.leader_lost = true;
                        put(std::size_t(taunted));
                        picked.next_act = now_ms + 40;
                        picked.scheduled_older_think_ms.reset();
                        picked.chase = caster.merc ? merc_foe_id() : player_foe_id();   // its Foe::id
                    }
                } else if (skill.srvdofunc == ServerDoFunction::kAttract) {
                    if (actor->attack_mon >= 0 && std::size_t(actor->attack_mon) < monsters.size()) {
                        auto& lure = monsters[std::size_t(actor->attack_mon)];
                        if (lure.alive() && !lure.align && swaps_ai(*game_data, lure)) {
                            // Attract (FUN_005c3b90 -> FUN_005c31f0): evil, FUN_0056e2f0(0x13), alive.
                            put(std::size_t(actor->attack_mon));
                            lure.align = 1;
                            leave_party(monsters, lure);   // FUN_0056e580 (0x5c3c51), after its alignment
                            // FUN_005c3b30 asks FUN_005c31f0 of each unit walked too: evil, swaps_ai, alive, out of town
                            // (these monsters' level is), and so the caster's enemy.
                            within(lure.unit.x, lure.unit.y, calc(skill, skill.aurarange, lvl), [&](std::size_t index) {
                                auto& other = monsters[index];
                                if (!other.align && other.alive() && swaps_ai(*game_data, other)) set(other, 2, lure.id);
                            });
                        }
                    }
                } else {
                    within(skill.srvdofunc == ServerDoFunction::kStateAroundCaster ? caster.x : caster.to_x, skill.srvdofunc == ServerDoFunction::kStateAroundCaster ? caster.y : caster.to_y, calc(skill, skill.aurarange, lvl), put,
                           skill.srvdofunc == ServerDoFunction::kStateAroundCaster);   // do 6: FUN_005db1c0 -> FUN_0056b7e0
                }
                break;
            }
            // Double Throw (do 74, FUN_005d88b0): each hand's throwing weapon
            // flies at the target as its missile (weapons.txt missiletype),
            // with calc1 damage % (stat 25), spending one of it (FUN_0056ecb0's
            // last argument 1 -> FUN_0056c3f0) and toht (stat 19, FUN_006449f0);
            // none left, none flies.
            // Each event one hand (throw_hand by FUN_00535bc0's hand; player_modes runs the sequence).
            // Throw (do 3, FUN_0056f460): the item rules::throw_hand takes (the
            // wielded weapon, or the other hand's) flies as its missile
            // (weapons.txt missiletype) and one of it is spent. Its
            // FUN_0056c600 puts the throw mastery on the missile (stat 0x13 +
            // FUN_00645720 kind 0, stat 0x19 = kind 1), no skill bonus: here the
            // player's fighter carries it while throwing (player_fighter), as it
            // does the weapon's throw damage (minmisdam / maxmisdam).
            case ServerDoFunction::kThrow:
            case ServerDoFunction::kLeftHandThrow:                   // FUN_0056f550
                if (const int index = d2d::rules::throw_hand(game_data->rules, actor->character.items, nullptr, skill.srvdofunc == ServerDoFunction::kLeftHandThrow); index >= 0 && actor->character.items[std::size_t(index)].quantity > 0)
                    if (const auto found_thrown = game_data->thrown.find(actor->character.items[std::size_t(index)].code); found_thrown != game_data->thrown.end())
                        if (const auto found = game_data->missiles.find(found_thrown->second); found != game_data->missiles.end()) {
                            auto& thrown = launch(found->second, skill, lvl, actor->player.x, actor->player.y, actor->cast_x - actor->player.x, actor->cast_y - actor->player.y, found->second.range + found->second.lev_range * lvl, now_ms);
                            if (level && throwing_potion(*game_data, actor->character.items[std::size_t(index)].code)) lob(*level, thrown);   // FUN_0056ee90; the client's do 2, FUN_004c60a0
                            spend_ammo(index);
                        }
                break;
            case ServerDoFunction::kDoubleThrow:                     // with no sequence (none for the class): both hands
                for (const int slot : { d2d::d2s::body_location::kRightArm, d2d::d2s::body_location::kLeftArm }) throw_hand(skill, lvl, slot, now_ms);
                break;
            // Find Potion (do 69, FUN_005d81c0) / Find Item (72, FUN_005d8780):
            // a corpse not yet searched (state 0x76), at calc1 %: a potion
            // (FUN_005d8100), or the monster's treasure again (FUN_005a8000,
            // a tier by Param1..4, which FUN_005a8000 never reads: the monster's
            // own class, bugs.md #44); the potion by the act and difficulty
            // (rules::find_potion). The potion's request (FUN_0056dab0, ECX the game, EDX the corpse,
            // 0x5d8270): its class from the code (FUN_00633680; -1 makes nothing, never so here: the
            // table always names one), placed from the corpse's spot (FUN_00555da0, none free: nothing),
            // quality 2 (+0x30), its level the corpse's (FUN_00558200: stat 0xc, at least 1): loot.put's.
            case ServerDoFunction::kFindPotion: case ServerDoFunction::kFindItem: {
                const int corpse_index = corpse_near(actor->cast_x, actor->cast_y, skill.srvstfunc);   // the do's test is the start's
                if (corpse_index < 0) break;
                auto& corpse = monsters[std::size_t(corpse_index)];
                corpse.corpse_used = true;
                sheds_blood(corpse, 5, false, now_ms);                                  // client do 38 and 40 (FUN_004c7cb0, FUN_004c7f00)
                if (int(seed(100)) >= calc(skill, skill.calc[0], lvl)) break;           // the caster's seed (0x5d824b), as the potion's (0x5d813a)
                if (skill.srvdofunc == ServerDoFunction::kFindItem) { const auto [players, nearby] = drop_counts(); loot.drop(corpse, spawning.game, now_ms, players, nearby); break; }
                const std::string code = d2d::rules::find_potion(level ? level->id : 1, game_difficulty, int(seed.next() % 100), skill.par[2], skill.par[3]);
                loot.put({ code, 2, 0 }, corpse.unit.x, corpse.unit.y, corpse.stats.level, spawning.game, now_ms);
                break;
            }
            default: break;
        }
    }

// The player's combat modes this frame: dead, the death plays out
// (true once it's over: a Resurrect may respawn); a swing strikes, and
// ends — `held` (the left skill sent again), the next follows; a
// flinch or block ends.
auto Fight::player_modes(bool held, std::uint32_t now_ms, float elapsed) -> bool {
        if (dead()) {
            if (actor->pmode == kModeDT && now_ms >= actor->pmode_until) set_pmode(kModeDD, now_ms);
            return actor->pmode == kModeDD;
        }
        if (attack_mode(actor->pmode)) {
            strike(now_ms);
            if (actor->smove.active) skill_step(now_ms, elapsed);
            while (actor->charge_next_do != 0 && now_ms >= actor->charge_next_do) charge_do(actor->charge_next_do, false);
            if (now_ms >= actor->pmode_until) {
                if (actor->kicks_left > 0 && next_target()) {
                    --actor->kicks_left;                            // a chain whose swing never struck; else the hits go on the action frame (repeat_hit, talon_kicks)
                    set_pmode(swing_mode(), now_ms);
                    actor->pstruck = false;
                    return false;
                }
                actor->kicks_left = 0;
                actor->strafe_left = 0;                             // arrows left when the swing ends are lost
                actor->seq = {};
                actor->smove = {};
                if (!actor->leap) actor->landing_held = false;
                actor->charge_next_do = 0;
                actor->direct_swing = false;
                actor->seq_loop = 0;
                actor->pmode = -1; actor->player.mode_ms = now_ms;
                actor->item_charge = {};                            // the swing's over: skill_level is the character's again
                if (!held) actor->attack_mon = actor->attack_player = -1;
            }
        } else if (actor->pmode == kModeSC) {                       // a self cast: its state on the action frame
            if (!actor->pstruck && now_ms >= actor->player.mode_ms + actor->action_ms) {
                actor->pstruck = true;
                const auto* skill = game_data->skills.get(actor->swing_skill);
                // A shift back's do gives 0, so with no srvmissile FUN_0056f7f0 stops
                // before the cost; FUN_0056f020 still starts the delay.
                const bool shifted_back = skill && skill->srvdofunc == ServerDoFunction::kShapeShift && shift_back(*skill);
                if (shifted_back) actor->owed = {};
                else settle_cast();
                do_sounds(now_ms);
                if (shifted_back) {
                    // nothing goes on
                } else if (skill && skill->srvdofunc == ServerDoFunction::kBookOrScroll) {
                    actor->portal_due = true;                         // Town Portal (FUN_005bf3d0): the World reads the item that feeds it
                    actor->portal_skill = actor->swing_skill;
                } else if (skill && missile_skill(*skill)) {
                    fire(*skill, now_ms);
                } else if (skill && spot_skill(*skill)) {
                    const bool was_reassigned = std::exchange(actor->reassigned, false);
                    spot(*skill, now_ms);
                    // Teleport's do (FUN_005ca360) returns 0 on every refusal, and FUN_0056f7f0 then stops before the payment (0x56fa3d; srvmissile -1): a refused hop is free.
                    if (skill->srvdofunc == ServerDoFunction::kTeleport && !actor->reassigned) actor->character.stats.values[d2d::d2s::kMana] += actor->last_paid;
                    actor->reassigned = actor->reassigned || was_reassigned;
                } else if (skill && summon_skill(*skill)) {
                    summon(*skill, now_ms);
                } else if (skill && skill->srvdofunc == ServerDoFunction::kUnsummon) {
                    if (Pet* pet = unsummonable(actor->cast_unit)) {
                        pet->monster.hit_points = 0;
                        set_mode(*game_data, pet->monster, "DT", now_ms);
                    }
                } else if (skill && skill->srvdofunc == ServerDoFunction::kEnchant && enchant_unit(*skill, skill_level ? skill_level(skill->id) : 1, now_ms)) {
                    // on the unit named
                } else if (skill) {
                    // FUN_005d6630 returns 0 when Cloak of Shadows is already active; FUN_0056f7f0 stops before payment (0x56fa3d).
                    if (!start_state(*skill, skill_level ? skill_level(skill->id) : 1, now_ms))
                        actor->character.stats.values[d2d::d2s::kMana] += actor->last_paid;
                }
                start_delay(now_ms);
            }
            if (now_ms >= actor->pmode_until) { actor->pmode = -1; actor->player.mode_ms = now_ms; actor->item_charge = {}; if (!actor->leap) actor->landing_held = false; if (!held) actor->attack_mon = actor->attack_player = -1; }
        } else if ((actor->pmode == kModeGH || actor->pmode == kModeBL) && now_ms >= actor->pmode_until) {
            actor->pmode = -1; actor->player.mode_ms = now_ms;
        }
        return false;
    }

// Its striker's gear item_freeze (stat 134, FUN_005bfc60), item_howl (112, FUN_005bfa10) and skill on hit (198,
// FUN_005c0470: item_event_skills, the record's hit flag 0x20 always there for these events), domeleedamage /
// domissiledamage as FUN_0057c6c0 raises them on a landed hit (Blow::missile: event 6), rolled on the wearer's
// seed: the player's or the merc's (a pet's fighter has neither stat). The freeze: rules::item_freeze_length off the
// two levels (stat 12), a record of that freeze alone through FUN_0057c6c0 (frozen_armor_freeze, the wearer's cold
// pierce). The howl: a monster no champion, unique or superunique (FUN_005a0180 mask 0xc), a roll out of 128
// under the value (rules::howl_roll), Howl's run for 0x14 frames (FUN_005ddd00's length at 0x5dddbf: the caller's
// push at 0x5bfa7c).
// The three run in the order the wearer's hooks do (rules::item_hooks): the newest key first, so of one item skill on
// hit (198), then Crushing Blow (136) and Open Wounds (135), then the freeze (134), then the howl (112). Their draws are
// made together in that order by rules::strike_hooks (Fighter::hook_order, Blow::hook_rolls; FUN_005c0c30 walks the
// hooks, each handler on the wearer's seed); the freeze and the howl here take theirs from the blow, the values the blow
// carried, and a skill cast inside its hook (HookOutcome::cast, cast_in_hooks) isn't cast again. A blow with none (a
// fighter without an order: a pet's, a fan's side missile) rolls them now.
auto Fight::item_hit_events(std::size_t monster_index, const d2d::rules::Blow& blow, int striker, std::uint32_t now_ms) -> void {
        if (!blow.striker_events) return;
        const bool by_merc = striker == merc_foe_id();
        if (!by_merc && striker != player_foe_id()) return;
        if (by_merc && !actor->merc) return;
        constexpr std::array kHitStats{ d2d::rules::kStatHowl, d2d::rules::kStatFreeze, d2d::rules::kStatSkillOnHit };
        bool froze = false, howled = false;
        for (const auto& hook : worn_hooks(by_merc, kHitStats)) {
            if (hook.stat == d2d::rules::kStatFreeze && !froze) { froze = true; item_freeze(monster_index, blow, by_merc, now_ms); }
            else if (hook.stat == d2d::rules::kStatHowl && !howled) { howled = true; item_howl(monster_index, blow, by_merc, now_ms); }
            else if (hook.stat == d2d::rules::kStatSkillOnHit && (!by_merc || actor->merc->alive())) {
                const auto* drawn = d2d::rules::rolled_hook(blow.hook_rolls, hook.stat, hook.layer);
                if (!drawn || !drawn->cast) item_event_skill(d2d::rules::event_skill(hook), by_merc, int(monster_index), true, true, now_ms, drawn ? drawn->result : -1);
            }
        }
        if (!froze) item_freeze(monster_index, blow, by_merc, now_ms);   // a blow made before its gear came off
        if (!howled) item_howl(monster_index, blow, by_merc, now_ms);
    }

// FUN_005bfc60's freeze: the length player_blow drew in the hooks' order (Blow::hook_rolls), else drawn now.
auto Fight::item_freeze(std::size_t monster_index, const d2d::rules::Blow& blow, bool by_merc, std::uint32_t now_ms) -> void {
        if (blow.item_freeze <= 0) return;
        const auto* drawn = d2d::rules::rolled_hook(blow.hook_rolls, d2d::rules::kStatFreeze);
        auto& seed = striker_seed(by_merc ? merc_foe_id() : player_foe_id());
        const int wearer_level = by_merc ? actor->merc_st.level : int(actor->character.stats.get(d2d::d2s::kLevel));
        if (const int length = drawn ? drawn->result : d2d::rules::item_freeze_length(blow.item_freeze, wearer_level, monsters[monster_index].stats.level, blow.missile, seed); length > 0)
            frozen_armor_freeze(monster_index, length, by_merc ? int(merc_gear().sum[d2d::d2s::kPassiveColdPierce]) : pierce()[2], now_ms);
    }

// FUN_005bfa10's howl: the roll player_blow drew in the hooks' order (Blow::hook_rolls), else drawn now.
auto Fight::item_howl(std::size_t monster_index, const d2d::rules::Blow& blow, bool by_merc, std::uint32_t now_ms) -> void {
        constexpr int kHowlFrames = 0x14;
        if (blow.item_howl <= 0) return;
        auto& target = monsters[monster_index];
        auto& seed = striker_seed(by_merc ? merc_foe_id() : player_foe_id());
        const bool special = target.boss == d2d::rules::Boss::champion || target.boss == d2d::rules::Boss::unique || target.boss == d2d::rules::Boss::superunique;
        const auto* drawn = d2d::rules::rolled_hook(blow.hook_rolls, d2d::rules::kStatHowl);
        if (!special && (drawn ? drawn->result > 0 : d2d::rules::howl_roll(blow.item_howl, seed))) howl_run(target, kHowlFrames, now_ms);
    }

// Whirlwind ends where it was sent (or at a wall); Charge follows its
// monster; a leap flies over whatever's below and lands on its
// landing event.
auto Fight::skill_step(std::uint32_t now_ms, float elapsed) -> void {
        const auto* skill = game_data->skills.get(actor->swing_skill);
        const Hero* charged_player = skill && skill->srvdofunc == ServerDoFunction::kCharge && actor->attack_mon < 0 ? hero_of(actor->attack_player) : nullptr;
        if (skill && skill->srvdofunc == ServerDoFunction::kCharge && actor->attack_mon >= 0) {
            actor->smove.target_x = monsters[std::size_t(actor->attack_mon)].unit.x; actor->smove.target_y = monsters[std::size_t(actor->attack_mon)].unit.y;
        } else if (charged_player) {
            actor->smove.target_x = charged_player->player.x; actor->smove.target_y = charged_player->player.y;
        }
        const bool whirl = skill && skill->srvdofunc == ServerDoFunction::kWhirlwind;
        const bool charge = skill && skill->srvdofunc == ServerDoFunction::kCharge;
        float aim_x = actor->smove.target_x, aim_y = actor->smove.target_y;
        if (whirl || charge) {                                          // on to its route's next point
            auto& route = actor->smove.route;
            while (!route.empty() && std::hypot(route.front().first - actor->player.x, route.front().second - actor->player.y) < 0.05f) route.erase(route.begin());
            if (whirl && !route.empty()) std::tie(actor->smove.target_x, actor->smove.target_y) = route.front();
            if (!route.empty()) std::tie(aim_x, aim_y) = route.front();   // a charge's route, then its target where it is now
        }
        const float dx = aim_x - actor->player.x, dy = aim_y - actor->player.y, distance = std::hypot(dx, dy);
        const bool point_charge = actor->smove.at_point && charge;
        // Charge at a unit runs on until FUN_00622c40 has it in reach (FUN_005cf900 0x5cf9c5), not a fixed distance.
        const bool charge_at_monster = skill && skill->srvdofunc == ServerDoFunction::kCharge && actor->attack_mon >= 0;
        const bool arrived = charge_at_monster ? melee_reach_to(monsters[std::size_t(actor->attack_mon)], false, false)
                             : charged_player  ? melee_reach_to(*charged_player, false, false)
                                               : distance <= kMeleeReach;
        if (distance < 0.05f || (!whirl && !point_charge && !actor->smove.fly && arrived)) {
            if (whirl) { actor->pmode_until = now_ms; actor->landing_held = false; }
            else if (point_charge || (charge && !charge_at_monster && !charged_player)) charge_do(now_ms, true);   // its path's end (flag 2), a lost target's too
            return;
        }
        face(actor->player, direction16(dx, dy));                     // a moving skill's facing, now and goal: no turn left over
        const float step = std::min(actor->smove.speed * elapsed, distance), next_x = actor->player.x + dx / distance * step, next_y = actor->player.y + dy / distance * step;
        auto walk_shape = actor->player.shape;
        if (whirl) walk_shape.mask = 0x401;                             // FUN_00648ce0(path, 0x401) once the path is made
        // A charge's units (mask 0x1c09) block it as the walls do, its target's stamp aside (FUN_00649560's flag 0x800).
        const auto units_in_way = [&] {
            if (!charge) return false;
            Crowd around;
            crowd_around(around, next_x, next_y);
            const UnitState* target = charge_at_monster ? &monsters[std::size_t(actor->attack_mon)].unit : charged_player ? &charged_player->player : nullptr;
            std::erase(around.units, target);
            if (charge_at_monster) std::erase_if(around.held, [&](const auto& mark) { return mark.first == &monsters[std::size_t(actor->attack_mon)].landing_mark; });   // and its leap's landing
            return around.at(next_x, next_y, &actor->player);
        };
        if (!actor->smove.fly && (whirl ? level->unit_blocked(next_x, next_y, walk_shape) : level->unit_blocked(next_x, next_y) || units_in_way())) {
            if (whirl) { actor->pmode_until = now_ms; actor->landing_held = false; }
            else if (charge) charge_do(now_ms, true);                   // its path ends short (flag 2)
            return;
        }
        actor->player.x = next_x; actor->player.y = next_y;
    }

// Charge's do (FUN_005cf900) at its frame: rules::charge_do on what it sees, applied. While it runs (seq_loop: the
// node's flag 1) it comes every game frame (charge_next_do, as game.exe's do queues one a frame on), and the lap
// (mode_ms) starts over at row 0 after 7. In reach: the move stops, row 8, and the attack's do a frame on, which
// strikes and plays from row 7. `path_ended` (flag 2) is skill_step's: walls or units in the way (0x465397..0x4653a6),
// or a point charge there. The target is found while its index or player is (FUN_00552f60); in the attack also
// alive (FUN_005541b0). Picks are FUN_0056bd10's within 3 (flags 3), from the target's id at the path's end, from
// any in the attack. FUN_00622c40's extra is 0 for a player charger.
auto Fight::charge_do(std::uint32_t at_ms, bool path_ended) -> void {
        d2d::rules::ChargeSeen seen;
        seen.running = actor->seq_loop;
        seen.path_ended = path_ended;
        const bool on_monster = actor->attack_mon >= 0 && std::size_t(actor->attack_mon) < monsters.size();
        const Hero* on_player = on_monster ? nullptr : hero_of(actor->attack_player);
        seen.target_found = on_monster || on_player != nullptr;
        const bool reach = on_monster ? melee_reach_to(monsters[std::size_t(actor->attack_mon)], false, false) : on_player && melee_reach_to(*on_player, false, false);
        const bool alive = on_monster ? monsters[std::size_t(actor->attack_mon)].alive() : on_player && on_player->pmode != kModeDT && on_player->pmode != kModeDD;
        seen.target_in_reach = reach && (seen.running || alive);
        seen.since = int((at_ms - actor->player.mode_ms) / 40);
        int pick = -1;
        if (path_ended || !seen.running) {
            pick = pick_after(foes_within(3), seen.running ? actor->attack_mon : -1);
            seen.pick_found = pick >= 0;
            seen.pick_in_reach = seen.pick_found && melee_reach_to(monsters[std::size_t(pick)], false, false);
        }
        const auto done = d2d::rules::charge_do(seen);
        actor->seq_loop = done.running;
        if (done.stop) actor->smove.active = false;
        if (done.row >= 0) {
            actor->player.mode_ms = at_ms - std::uint32_t(done.row) * actor->seq_frame_ms;
            actor->seq_struck = seq_events(at_ms);
            actor->seq_sounded = seq_events(at_ms, 3);
        }
        if (done.take_pick || done.strike == d2d::rules::ChargeStrike::kPick) {
            actor->attack_mon = pick;
            actor->attack_player = -1;
        }
        actor->charge_next_do = done.do_next_frame && !done.no_more_do ? at_ms + 40 : 0;
        if (done.running) actor->pmode_until = ~0u;
        else if (done.end_next_frame) actor->pmode_until = at_ms + 40;
        else actor->pmode_until = actor->player.mode_ms + std::uint32_t(actor->seq.size()) * actor->seq_frame_ms;   // the sequence's end
        if (done.strike != d2d::rules::ChargeStrike::kNone) hit(at_ms, kMeleeReach + 0.5f);   // FUN_0057ec10's roll is the hit's
    }

// A moving skill's event frame (its srvdofunc):
// Whirlwind (FUN_005d9580): when its hit timer allows (FUN_005d9320:
// every 4..16 frames by the attack's speed), one hit (two with two
// weapons) on the next enemy within 5 subtiles (round by id), a hostile player too,
// landing only in the weapon's melee reach (FUN_00622c40, `extra` 1);
// Charge (FUN_005cf900): its do comes by frame, not by event (charge_do);
// Leap Attack (FUN_005da7e0): takeoff, landing beside the monster, the
// strike (FUN_005da660: knockback, a stun on it ends).

// Whirlwind's pass (FUN_005d9580 -> FUN_005d9320): its first (+0x24 still 0) strikes once and comes back 4
// frames on. Each later one, at its time, comes back the gap of the weapon FUN_00535bc0 picks for weapsel 2
// (rules::weapsel2_pick: component 5's, the wielded one, or 6's when 5's is none or no weapon, or when 6's is a
// weapon and the node's flag 0x2000 is set; a usable weapon, else FUN_0063c9b0's first usable one in hand) on: its attack frames (FUN_0062a710:
// the item's own IAS and WSM, not the player's) banded by whirlwind_gap, 10 with no weapon; from the time it
// was due, or from now when that's past. It strikes twice when both hands' components are melee weapons
// (FUN_005d92d0: ItemTypes 0x2e, usable or not; rules::two_melee), else once. A classic game has no timer
// (FUN_005d9320 returns 1 when game +0x70 is 0): one strike on every event. Each strike's blow swings the
// weapon the same pick names then. After each strike, and on a pass that finds no unit (it stops there), the
// flag flips (0x5d978c): the hands alternate strike by strike across the passes, the gap with them.
auto Fight::move_event(const d2d::rules::Skill& skill, std::uint32_t now_ms) -> void {
        if (skill.srvdofunc == ServerDoFunction::kWhirlwind) {
            if (game_expansion && now_ms < actor->whirl_next) return;
            const bool two_class = actor->character.character_class == d2d::d2s::kBarbarian
                                   || actor->character.character_class == d2d::d2s::kAssassin;   // FUN_006235a0
            // FUN_00535bc0 runs again for each strike: a strike's hit can use up or break an item (out_of_ammo,
            // wield_leaves), so the hands are read afresh each time.
            const auto picked = [&]() -> const d2d::d2s::Item* {
                const auto worn = d2d::rules::worn_items(game_data->rules, actor->character.items);
                const auto* row = d2d::rules::weapsel2_pick(worn, two_class, actor->whirl_left);
                return row ? &actor->character.items[std::size_t(row->index)] : nullptr;
            };
            const bool dual = d2d::rules::two_melee(d2d::rules::worn_items(game_data->rules, actor->character.items));
            int strikes = 1;
            if (game_expansion && !actor->whirl_begun) {
                actor->whirl_begun = true;
                actor->whirl_next = now_ms + 4 * 40;
            } else if (game_expansion) {                            // classic leaves whirl_next: it marks the whirl (uninterruptable)
                const auto* weapon = picked();
                const auto gap = std::uint32_t(weapon ? d2d::rules::whirlwind_gap(weapon_attack_frames(*game_data, *weapon, actor->character.character_class)) : 10) * 40;
                actor->whirl_next = actor->whirl_next + gap < now_ms ? now_ms + gap : actor->whirl_next + gap;
                strikes = dual ? 2 : 1;
            }
            // The pass's pick (FUN_0056bd10 from 0x5d969f, x and y 0, radius 5) walks the units round the whirler with
            // FUN_0056b7e0: each at its whole subtile within 5 subtiles of the whirler's (tools/emu/whirlwind_reach.py).
            constexpr int kWhirlReach = 5;
            const int at_x = actor->player.x.subtile(), at_y = actor->player.y.subtile();
            for (int strike = 0; strike < strikes; ++strike) {
                std::vector<int> nearby;
                for (std::size_t i = 0; i < monsters.size(); ++i)
                    if (monsters[i].targetable() && d2d::rules::area_reach(monsters[i].unit.x.subtile() - at_x, monsters[i].unit.y.subtile() - at_y, kWhirlReach))
                        nearby.push_back(int(i));
                // A player hostile to it is an enemy of the pass too (FUN_00554200: may_strike), after the monsters as the
                // other walks here; the round goes on from the one struck last, monsters then players.
                std::vector<int> players_near;
                for (const Hero* other : heroes)
                    if (may_strike(*other) && d2d::rules::area_reach(other->player.x.subtile() - at_x, other->player.y.subtile() - at_y, kWhirlReach))
                        players_near.push_back(other->id);
                const bool found = !nearby.empty() || !players_near.empty();
                if (found) {
                    const bool on_player = actor->attack_mon < 0 && actor->attack_player >= 0;
                    const auto next = on_player ? nearby.end() : std::ranges::upper_bound(nearby, actor->attack_mon);
                    const auto next_player = on_player ? std::ranges::find(players_near, actor->attack_player) : players_near.end();
                    if (next != nearby.end()) { actor->attack_mon = *next; actor->attack_player = -1; }
                    else if (!on_player && !players_near.empty()) { actor->attack_mon = -1; actor->attack_player = players_near.front(); }
                    else if (on_player && next_player != players_near.end() && next_player + 1 != players_near.end()) actor->attack_player = *(next_player + 1);
                    else if (!nearby.empty()) { actor->attack_mon = nearby.front(); actor->attack_player = -1; }
                    else { actor->attack_mon = -1; actor->attack_player = players_near.front(); }
                    const auto* weapon = picked();                              // weapsel 2 by the flag
                    actor->blow_hand = weapon ? (weapon->slot == d2d::d2s::body_location::kLeftArm ? 1 : 0) : -1;
                    // The roll (FUN_0057ec10, 0x5d96ee) and the resolve (FUN_0057d4f0, 0x5d9781) each ask
                    // FUN_00622c40(whirler, unit, 1) (0x57eca6, 0x57d584): a unit the pick found past the
                    // weapon's melee reach, or behind a wall, is not struck (tools/emu/whirlwind_melee_gate.py).
                    hit(now_ms);
                    actor->blow_hand = -1;
                }
                actor->whirl_left = !actor->whirl_left;
                if (!found) break;
            }
            return;
        }
        if (skill.srvdofunc == ServerDoFunction::kCharge) return;   // its do runs by frame (charge_do): the run's do cleared the row events
        // Leap Attack: the first event takes off, the second lands, the third strikes.
        const Hero* leap_player = actor->attack_mon < 0 ? hero_of(actor->attack_player) : nullptr;
        if (actor->seq_struck == 1 && (actor->attack_mon >= 0 || leap_player || actor->smove.at_point)) {
            const auto* target = actor->attack_mon >= 0 ? &monsters[std::size_t(actor->attack_mon)].unit : leap_player ? &leap_player->player : nullptr;
            const bool held = actor->landing_held;                // its start's spot, wherever the target has gone since
            const float target_x = held ? actor->landing_mark.x : target ? target->x : actor->move_x, target_y = held ? actor->landing_mark.y : target ? target->y : actor->move_y;
            if (!target && level->unit_blocked(target_x, target_y)) return;
            const float dx = target_x - actor->player.x, dy = target_y - actor->player.y;
            const float distance = std::max(std::hypot(dx, dy), 0.01f);
            const float land = std::max(distance - (target && !held ? kMeleeReach * 0.8f : 0.f), 0.f);
            std::uint32_t air = actor->seq_frame_ms;
            for (std::size_t k = seq_at(now_ms) + 1; k < actor->seq.size() && actor->seq[k].event != 1; ++k) air += actor->seq_frame_ms;
            actor->smove = { actor->player.x + dx / distance * land, actor->player.y + dy / distance * land, land / (float(air) / 1000.f), land > 0.f, true };
            actor->smove.from_x = actor->player.x; actor->smove.from_y = actor->player.y; actor->smove.took_off = now_ms;
            face(actor->player, direction16(dx, dy));
        } else if (actor->seq_struck == 2) {
            if (actor->smove.active) { actor->player.x = actor->smove.target_x; actor->player.y = actor->smove.target_y; }
            actor->smove = {};
            // 0x4c8890: the client takes the landing's mark off.
            actor->landing_held = false;
        } else if (actor->seq_struck >= 3) {
            // FUN_005da490 (the client's FUN_004c8ed0): the unit aimed at, there or not (out of reach FUN_0057ec10 misses);
            // at a spot, the lowest id FUN_0056bd10 finds in melee reach (flags 0x20003, the weapon's range + 4); none, no
            // strike (FUN_005da660).
            if (actor->attack_mon < 0 && !hero_of(actor->attack_player)) {
                actor->attack_mon = pick_after(in_reach(), -1);
                actor->attack_player = -1;
                if (actor->attack_mon < 0)
                    for (const Hero* other : heroes)
                        if (may_strike(*other) && melee_reach_to(*other, false) && (actor->attack_player < 0 || other->id < actor->attack_player)) actor->attack_player = other->id;
            }
            hit(now_ms, -1.f);
        }
    }

}  // namespace d2d::game
