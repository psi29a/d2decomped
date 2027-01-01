// SPDX-License-Identifier: GPL-3.0-or-later
// The bodies of combat.hpp's functions; the older ones' notes are in the header, newer ones' above their definitions.
#include "combat.hpp"

#include "item_events.hpp"
#include "item_price.hpp"
#include "missile_damage.hpp"
#include "monsters.hpp"
#include "montypes.hpp"
#include "points.hpp"
#include "rules.hpp"
#include "wear.hpp"

#include <d2s.hpp>
#include <d2s_items.hpp>

#include <algorithm>
#include <array>
#include <cstddef>
#include <cstdint>
#include <limits>
#include <optional>
#include <span>
#include <tuple>
#include <utility>
#include <vector>

namespace d2d::rules {

// Chance to hit in percent (FUN_0057d9b0): negative defense adds to the
// attack rating (and vice versa); c = AR x 100 / (AR + DEF), then
// c x 2 x alvl / (alvl + dlvl), clamped to 5..95.
int hit_chance(int attack_rating, int def, int alvl, int dlvl) {
    std::int64_t attack = attack_rating, defense = def;
    if (defense < 0) { attack -= defense; defense = 0; }
    if (attack < 0) { defense -= attack; attack = 0; }
    const std::int64_t chance = attack + defense != 0 ? attack * 100 / (attack + defense) : 100;
    return int(std::clamp<std::int64_t>(chance * 2 * alvl / std::max(alvl + dlvl, 1), 5, 95));
}

// A loaded weapon's base damage stats (FUN_0062cbe0, 0x62d495..0x62d6f9):
// low quality (FUN_00627e70 == 1) sets each melee stat whose byte isn't 0 to
// byte x 3 >> 2, at least 1 (min) or 2 (max), and the throw pair (0x9f /
// 0xa0) only when the max byte isn't 0, the min at least 1 even from a 0
// byte; any other quality takes the bytes as they are (the throw pair again
// only with a max). Ethereal (FUN_0062a8d0) then takes each x 3 / 2, as
// FUN_0065e4d0 does on a new one.
// A new one (`fresh`, not loaded since it was made) holds what FUN_005563d0 and the low step FUN_005c2d40
// gave it: the bytes (each only when not 0; the throw pair only with a max byte), then for a low weapon each
// melee stat x 75 / 100 at least 1 (min) or 2 (max), a 0 too (0x5c2e8a..0x5c2ee4); a throwable's
// (FUN_0062ba80: its ItemTypes Throwable) throw pair through FUN_005c0d40 the same, its min at least 2 and
// its max at least 1 (ESI at 0x5c2f0c / 0x5c2f33), a 0 too; ethereal x 3 / 2 after. x 75 / 100 is the load's
// x 3 >> 2 for any value from 0 up: they differ only in those floors.
std::pair<int, int> weapon_base_damage(int min_byte, int max_byte, bool low, bool ethereal, bool thrown, bool fresh, bool throwable,
                                       int ethereal_mods) {
    int low_end = 0, high_end = 0;
    // A cube mod on an ethereal weapon takes its stats x 3 / 2 again (FUN_00660240 -> FUN_0065e4d0, each one
    // on what the last left), till a load makes them anew (Item::ethereal_mods isn't saved).
    const auto mods_on = [&](std::pair<int, int> made) {
        for (int mod = 0; ethereal && mod < std::clamp(ethereal_mods, 0, 32); ++mod) { made.first = made.first * 3 / 2; made.second = made.second * 3 / 2; }
        return made;
    };
    if (fresh && low) {
        const int set_min = !thrown || max_byte != 0 ? min_byte : 0, set_max = !thrown || max_byte != 0 ? max_byte : 0;
        if (!thrown) { low_end = std::max(set_min * 75 / 100, 1); high_end = std::max(set_max * 75 / 100, 2); }
        else if (throwable) { low_end = std::max(set_min * 75 / 100, 2); high_end = std::max(set_max * 75 / 100, 1); }
        else { low_end = set_min; high_end = set_max; }
        if (ethereal) { low_end = low_end * 3 / 2; high_end = high_end * 3 / 2; }
        return mods_on({ low_end, high_end });
    }
    if (thrown && max_byte == 0) return { 0, 0 };
    if (low) {
        if (min_byte != 0 || thrown) low_end = std::max(min_byte * 3 >> 2, 1);
        if (max_byte != 0) high_end = std::max(max_byte * 3 >> 2, 2);
    } else {
        low_end = min_byte;
        high_end = max_byte;
    }
    if (ethereal) { low_end = low_end * 3 / 2; high_end = high_end * 3 / 2; }
    return mods_on({ low_end, high_end });
}

// FUN_0057d8a0 (SUnitDmg.cpp), from FUN_0057d9b0 for a player attacker before the rating's %, in its 32-bit math:
// stat 115 nonzero zeroes the defense of a monster that is not a champion, unique or superunique (data +0x16 & 10,
// FUN_005a0180), a MonStats boss (FUN_0063e9f0) or a hireling (FUN_0063ee90); stat 116 over 0 is halved (toward
// zero) against a player and against such a boss, superunique (+0x16 & 2) or hireling, kept to 0..100, and takes
// MulDiv(defense, it, 100) off the defense; stats 123 / 124, nonzero, join the rating against a demon (MonStats
// +0xd & 0x20, FUN_0063e940) / the undead (+0xd & 0x18, FUN_0063e990). tools/emu/target_ac.py.
void target_defense(const Fighter& fighter, const Target& target, int& attack, int& defense) {
    const bool monster = target.unit_type == 1;
    if (fighter.ignore_target_def != 0 && monster && !target.special && !target.boss && !target.hireling) defense = 0;
    if (int pct = fighter.target_def_pct; pct > 0) {
        if (target.unit_type == 0 || (monster && (target.boss || target.superunique || target.hireling))) pct /= 2;
        pct = std::min(pct, 100);
        defense = int(std::uint32_t(defense) - std::uint32_t(mul_div(defense, pct, 100)));
    }
    if (fighter.demon_tohit != 0 && monster && target.demon) attack = int(std::uint32_t(attack) + std::uint32_t(fighter.demon_tohit));
    if (fighter.undead_tohit != 0 && monster && target.undead) attack = int(std::uint32_t(attack) + std::uint32_t(fighter.undead_tohit));
}

// FUN_0057d9b0's player branch: the rating (FUN_00622560) and the defense through target_defense, then the rating's
// % (119, the mastery's, the swing's) on top.
std::pair<int, int> player_to_hit(const Fighter& fighter, const Target& target, int swing_ar_pct) {
    int attack = fighter.ar_base, defense = target.armor_class;
    target_defense(fighter, target, attack, defense);
    return { std::max(int(std::int64_t(attack) * (100 + fighter.ar_pct + swing_ar_pct) / 100), 1), defense };
}

// FUN_005c3540 stores a player's (and a hireling's) curse or aura value whole; FUN_0057be00 then takes the unit's total
// stat (FUN_00625480: every state's list in it), adds the penalty, floors at -100 and caps at 75 + the max (95 at most):
// the lowering counts before the cap.
void add_resist(Fighter& fighter, std::size_t element, int value) {
    if (fighter.res_monster && value < 0 && fighter.res_base[element] >= 100) value /= 5;
    fighter.res_total[element] += value;
    fighter.res[element] = std::clamp(fighter.res_total[element], -100, fighter.res_max[element]);
}

// Builds the Fighter from the worn weapon / shield, the summed item stats
// (`sum`: everything worn and carried; `weapon_sum`: the weapon and what's
// socketed in it), the character's stats and class; defense and
// resistances come from the char panel's sums. Strength and dexterity are
// the unit's totals, its own (`stats`) + `sum`'s: FUN_0057b420,
// FUN_00622560 and FUN_00622720 read them through FUN_00625480, the totals
// FUN_006266c0 keeps (FUN_00626200: every list's, the gear's in).

//   damage (FUN_0057b420): the weapon's min/max with its own enhanced
//     damage 18 / 17 (+219 per level) — op 13 stats, which only touch the
//     item they're on — plus 21 / 22 (+218 per level) flat and 111 on both;
//     then one percentage: 25 damagepercent + str x StrBonus / 100 +
//     dex x DexBonus / 100 (at least -90). Barehanded 1-2 and no stat bonus.
//   attack rating (FUN_00622560): (dex - 7) x 5 + ToHitFactor + 19, x (1 +
//     119 %)
//   block (FUN_00622720, a shield only): (shield block + BlockFactor + 20) x
//     (dex - 15) / (clvl x 2), at most 75
//   elements: 48/49 fire, 50/51 lightning, 54/55 cold (56 ticks), 57/58
//     poison per tick in 256ths (59 ticks), 52/53 magic
//   136 crushing blow, 141 deadly strike, 337 critical
//   strike, 135 open wounds, 81 knockback, 60/62 life/mana steal, 93 IAS
//   (weapon speed WSM), 96 FRW, 99 FHR, 102 FBR, 33 / 32 defense vs melee /
//   missiles, 338 / 339 / 340 dodge / avoid / evade, 36 damage reduced %
//   (at most 50), 34 flat, 35 magic, 78 / 128 attacker takes damage /
//   lightning, 74 replenish life, 27 mana regeneration %.
//   masteries (FUN_00645830), in `sum` only when the weapon is their
//     passiveitype (the caller checks): 342 to-hit joins 119, 343 damage
//     joins 25, 344 crit rolls first; 348 weapon block (two claws).
Fighter make_fighter(const Tables& tables, const d2d::d2s::Item* weapon, const d2d::d2s::Item* shield,
                     const StatSum& sum, const StatSum& weapon_sum, const d2d::d2s::Stats& stats,
                     const ClassGains& gains, int defense, const std::array<int, 4>& res,
                     const d2d::d2s::Item* boots, bool thrown, const d2d::d2s::Item* other_hand, bool barbarian) {
    using namespace d2d::d2s;
    Fighter fighter;
    const auto stat = [&](int id) { return sum[std::size_t(id)]; };
    const auto weapon_stat = [&](int id) { return weapon_sum[std::size_t(id)]; };
    const std::int64_t clvl = std::max<std::int64_t>(stats.get(kLevel), 1), str = stats.get(kStr) + stat(kStr), dex = stats.get(kDex) + stat(kDex);
    const ItemBase* weapon_base = nullptr;
    if (weapon && item_usable(*weapon)) if (const auto found = tables.item_base.find(weapon->code); found != tables.item_base.end()) weapon_base = &found->second;   // a broken or 0x4000 one's stats are off (FUN_0055f850, FUN_0055dbc0)
    // FUN_00623c20: a weapon's Items +0x13c even when it's 0 (a blank "hit class"); hand to hand's 1 only without one.
    if (weapon) if (const auto found = tables.item_base.find(weapon->code); found != tables.item_base.end()) fighter.hit_class = found->second.hit_class;
    if (weapon) if (const auto* info = info_of(tables, *weapon)) fighter.two_handed = info->two_handed;   // FUN_006289c0 (FUN_00628980: Items +0x11c) on the owner's weapon (FUN_00623990, 0x64bab3)
    // In 256ths, as game.exe keeps them.
    // `thrown`: the weapon's throw damage (FUN_0064b860: stats 0x9f / 0xa0, minmisdam / maxmisdam).
    // The record's bytes through low quality and ethereal (weapon_base_damage), as the weapon's stats hold them.
    const bool low_quality = weapon && weapon->quality == 1, ethereal = weapon && weapon->ethereal, fresh = weapon && weapon->fresh;
    const int mods = weapon ? weapon->ethereal_mods : 0;
    const auto* weapon_info = weapon ? info_of(tables, *weapon) : nullptr;
    const auto weapon_type = weapon_info ? tables.types.find(weapon_info->type) : tables.types.end();
    const bool throws = weapon_type != tables.types.end() && weapon_type->second.throwable;   // FUN_0062ba80
    // The pair FUN_0057b420 reads (0x57b44f): stats 23 / 24 (2handmindam / 2handmaxdam, and the gear's flat damage there:
    // a two-hander's own +damage is written to 23 / 24 only) when FUN_0063d340 says two-handed, else 21 / 22.
    // item_base's mindam already holds a two-hander's pair; a 1or2handed one's is its one-hand pair, so it takes
    // 2handmindam when hands_wield says 2 (anyone but a Barbarian holding something beside it).
    const bool two_hand_wield = weapon_base && hands_wield(tables, weapon, other_hand ? other_hand : shield, barbarian) == 2;   // a merc's: its shield
    const bool either_two = two_hand_wield && weapon_info && weapon_info->one_or_two;
    const int flat_min = two_hand_wield ? kSecondaryMinDamage : kMinDamage, flat_max = two_hand_wield ? kSecondaryMaxDamage : kMaxDamage;
    const int pair_min = weapon_base ? (either_two ? weapon_base->min_2h : weapon_base->mindam) : 0;
    const int pair_max = weapon_base ? (either_two ? weapon_base->max_2h : weapon_base->maxdam) : 0;
    const auto [melee_min, melee_max] = weapon_base ? weapon_base_damage(pair_min, pair_max, low_quality, ethereal, false, fresh, throws, mods) : std::pair{ 0, 0 };
    const auto [throw_min, throw_max] = weapon_base ? weapon_base_damage(weapon_base->min_misdam, weapon_base->max_misdam, low_quality, ethereal, true, fresh, throws, mods) : std::pair{ 0, 0 };
    const int base_min = thrown ? throw_min : melee_min, base_max = thrown ? throw_max : melee_max;
    std::int64_t low = (weapon_base ? base_min * (100 + weapon_stat(kMinDamagePercent)) / 100 : 1) + stat(thrown ? kMinDamage : flat_min) + stat(kNormalDamage),
                 high = (weapon_base ? base_max * (100 + weapon_stat(kMaxDamagePercent) + weapon_stat(kMaxDamagePercentPerLevel) * clvl / 8) / 100 : 2) + stat(thrown ? kMaxDamage : flat_max)
                        + stat(kMaxDamagePerLevel) * clvl / 8 + stat(kNormalDamage);
    if (weapon_base) {
        fighter.throw_lo = int(std::int64_t(throw_min) * (100 + weapon_stat(kMinDamagePercent)) / 100 + stat(kMinDamage));
        fighter.throw_hi = int(std::int64_t(throw_max) * (100 + weapon_stat(kMaxDamagePercent) + weapon_stat(kMaxDamagePercentPerLevel) * clvl / 8) / 100
                               + stat(kMaxDamage) + stat(kMaxDamagePerLevel) * clvl / 8);
    }
    fighter.unit_min_pct = int(stat(kMinDamagePercent) - weapon_stat(kMinDamagePercent));
    fighter.unit_max_pct = int(stat(kMaxDamagePercent) - weapon_stat(kMaxDamagePercent));
    fighter.item_normal = weapon_base ? int(weapon_stat(kNormalDamage)) : 0;
    // FUN_005cfd20 asks FUN_00535bc0 for the weapon: for any class but a Barbarian or Assassin (FUN_006235a0) that is
    // FUN_0063c9b0's usable one in hand, the right hand's then the left's. Fight::player_fighter's `weapon` is that one
    // (gear_active skips an unusable item), so armed is a usable weapon here (Vengeance is the Paladin's); without one,
    // stats 21 / 22 at least 1 / 2 (vengeance_base), the bare 1-2 below taken off again.
    fighter.armed = weapon_base != nullptr;
    fighter.stat_lo = int(low - stat(kNormalDamage) - (weapon_base ? 0 : 1));
    fighter.stat_hi = int(high - stat(kNormalDamage) - (weapon_base ? 0 : 2));
    low = std::max<std::int64_t>(low, 1) << 8;
    high = std::max<std::int64_t>(high << 8, low + 256);
    const std::int64_t pct = std::max<std::int64_t>(stat(kDamagePercent) + stat(kPassiveMasteryMeleeDamage) + (weapon_base ? str * weapon_base->str_bonus / 100 + dex * weapon_base->dex_bonus / 100 : 0), -90);
    fighter.phys_lo = int(low); fighter.phys_hi = int(high); fighter.phys_pct = int(pct);
    if (weapon_base) {
        const auto info = tables.item_info.find(weapon->code);
        fighter.blunt = (info != tables.item_info.end() && type_is(tables, info->second.type, "blun")) || (!weapon_base->type2.empty() && type_is(tables, weapon_base->type2, "blun"));
    }
    fighter.undead_pct = int(stat(kUndeadDamagePercent));
    fighter.demon_pct = int(stat(kDemonDamagePercent));
    fighter.min = int(std::max<std::int64_t>((low + low * pct / 100) >> 8, 1));
    fighter.max = int(std::max<std::int64_t>((high + high * pct / 100) >> 8, fighter.min));
    fighter.ar_base = int(dex * 5 - 35 + gains.to_hit + stat(kToHit));
    fighter.ar_pct = int(stat(kToHitPercent) + stat(kPassiveMasteryMeleeToHit));
    fighter.ar_base_bare = fighter.ar_base;
    fighter.mastery_tohit = int(stat(kPassiveMasteryMeleeToHit));
    fighter.attack_rating = int(std::max<std::int64_t>(std::int64_t(fighter.ar_base) * (100 + fighter.ar_pct) / 100, 1));
    fighter.kick_lo = fighter.kick_hi = int(stat(kKickDamage));
    if (boots) if (const auto found = tables.item_base.find(boots->code); found != tables.item_base.end()) {
        fighter.kick_lo += found->second.mindam;
        fighter.kick_hi = std::max(fighter.kick_hi + found->second.maxdam, fighter.kick_lo);
        fighter.kick_pct = int(std::max<std::int64_t>(str * found->second.str_bonus / 100 + dex * found->second.dex_bonus / 100 + stat(kDamagePercent), -90)
                         + stat(kMaxDamagePercent) - weapon_stat(kMaxDamagePercent));
    }
    if (shield) if (const auto found = tables.item_base.find(shield->code); found != tables.item_base.end()) {
        fighter.smite_lo = found->second.mindam + int(stat(kNormalDamage));      // FUN_0057b420 adds stat 111 to both ends (0x57b4c3..0x57b4d6)
        fighter.smite_hi = found->second.maxdam + int(stat(kNormalDamage));
        fighter.smite_pct = int(str * found->second.str_bonus / 100 + dex * found->second.dex_bonus / 100 + stat(kDamagePercent));   // stats 18 / 17 join in melee_physical
    }
    if (shield) if (const auto found = tables.item_base.find(shield->code); found != tables.item_base.end() && found->second.block > 0)
        fighter.block = int(std::clamp<std::int64_t>((found->second.block + gains.block + stat(kToBlock)) * (dex - 15) / (clvl * 2), 0, 75));
    // Each element's mastery % (FUN_0057b7d0 -> FUN_0057a8e0): fire 329,
    // lightning 330, cold 331, poison 332, magic 357.
    const auto scaled = [&](std::int64_t value, int stat_id) { return int(value * (100 + stat(stat_id)) / 100); };
    fighter.elem = { { { scaled(stat(kFireMinDamage), kPassiveFireMastery), scaled(stat(kFireMaxDamage), kPassiveFireMastery) }, { scaled(stat(kLightningMinDamage), kPassiveLightningMastery), scaled(stat(kLightningMaxDamage), kPassiveLightningMastery) }, { scaled(stat(kColdMinDamage), kPassiveColdMastery), scaled(stat(kColdMaxDamage), kPassiveColdMastery) },
                 { scaled(stat(kPoisonMinDamage) * stat(kPoisonLength) / 256, kPassivePoisonMastery), scaled(stat(kPoisonMaxDamage) * stat(kPoisonLength) / 256, kPassivePoisonMastery) }, { scaled(stat(kMagicMinDamage), kPassiveMagicMastery), scaled(stat(kMagicMaxDamage), kPassiveMagicMastery) } } };
    fighter.cold_len = int(stat(kColdLength)); fighter.poison_len = int(stat(kPoisonLength));
    fighter.elem_stats = { { { int(stat(kFireMinDamage)), int(stat(kFireMaxDamage)) }, { int(stat(kLightningMinDamage)), int(stat(kLightningMaxDamage)) },
                             { int(stat(kColdMinDamage)), int(stat(kColdMaxDamage)) }, { int(stat(kPoisonMinDamage)), int(stat(kPoisonMaxDamage)) },
                             { int(stat(kMagicMinDamage)), int(stat(kMagicMaxDamage)) } } };
    fighter.record_poison_len = int(stat(kPoisonLength));   // a player's: player_fighter's, before poison_count
    fighter.poison_mastery = int(stat(kPassivePoisonMastery));
    fighter.stun_len = int(stat(kStunLength));
    fighter.crushing = int(stat(kCrushingBlow)); fighter.deadly = int(stat(kDeadlyStrike)); fighter.critical = int(stat(kPassiveCriticalStrike));
    // FUN_0057b7d0 (a player's or hireling's record) / FUN_0064b860 (a SrcDamage missile's, 0x64bcbb..0x64bcf3).
    fighter.bypass = (stat(kBypassUndead) != 0 ? 0x100 : 0) | (stat(kBypassDemons) != 0 ? 0x200 : 0) | (stat(kBypassBeasts) != 0 ? 0x400 : 0);
    fighter.mastery_crit = int(stat(kPassiveMasteryMeleeCritical)); fighter.weapon_block = int(stat(kPassiveWeaponBlock));
    fighter.open_wounds = int(stat(kOpenWounds));
    fighter.item_slow = int(stat(kItemSlow));
    fighter.item_freeze = int(stat(kStatFreeze)); fighter.item_howl = int(stat(kStatHowl));
    fighter.knockback = stat(kKnockback) > 0;
    fighter.prevent_heal = stat(kPreventHeal) > 0;
    fighter.ignore_target_def = int(stat(kIgnoreTargetDefense)); fighter.target_def_pct = int(stat(kTargetDefensePercent));
    fighter.demon_tohit = int(stat(kDemonToHit)); fighter.undead_tohit = int(stat(kUndeadToHit));
    fighter.life_steal = int(stat(kLifeDrainMinDamage)); fighter.mana_steal = int(stat(kManaDrainMinDamage));
    fighter.ias = int(stat(kFasterAttackRate)); fighter.wsm = weapon_base ? weapon_base->speed : 0; fighter.frw = int(stat(kFasterMoveVelocity)); fighter.fhr = int(stat(kFasterGetHitRate)); fighter.fbr = int(stat(kFasterBlockRate)); fighter.fcr = int(stat(kFasterCastRate));
    fighter.defense = defense;
    fighter.def_melee = int(stat(kArmorClassVsHandToHand)); fighter.def_missile = int(stat(kArmorClassVsMissile));
    fighter.dodge = int(stat(kPassiveDodge)); fighter.avoid = int(stat(kPassiveAvoid)); fighter.evade = int(stat(kPassiveEvade));
    fighter.dr_pct = int(std::min<std::int64_t>(stat(kDamageResist), 50)); fighter.dr_flat = int(stat(kNormalDamageReduction)); fighter.mdr = int(stat(kMagicDamageReduction));
    fighter.res = fighter.res_total = res;
    // Magic (the resist table 0x732980's row 4: stat 37, its max 38, no pierce): FUN_0057be00 gives a player no
    // difficulty penalty on it and caps it at 75 + its max (95 at most), -100 the least.
    fighter.res_magic = int(std::clamp<std::int64_t>(stat(kMagicResist), -100, std::min<std::int64_t>(75 + stat(kMaxMagicResist), 95)));
    fighter.absorb_pct = { int(stat(kAbsorbFirePercent)), int(stat(kAbsorbLightningPercent)), int(stat(kAbsorbColdPercent)), 0, int(stat(kAbsorbMagicPercent)) };
    fighter.absorb_flat = { int(stat(kAbsorbFire)), int(stat(kAbsorbLightning)), int(stat(kAbsorbCold)), 0, int(stat(kAbsorbMagic)) };
    fighter.thorns = int(stat(kAttackerTakesDamage)); fighter.thorns_light = int(stat(kAttackerTakesLightningDamage)); fighter.thorns_pct = int(stat(kThornsPercent));
    fighter.life_regen = int(stat(kHitPointRegeneration)); fighter.mana_regen = int(stat(kManaRecoveryBonus));
    return fighter;
}

Fighter simple_fighter(int min, int max, int attack_rating, int defense) {
    Fighter fighter;
    fighter.min = min; fighter.max = std::max(max, min); fighter.attack_rating = fighter.ar_base = attack_rating; fighter.defense = defense;
    fighter.phys_lo = min << 8; fighter.phys_hi = fighter.max << 8;
    fighter.stat_lo = min; fighter.stat_hi = fighter.max;
    return fighter;
}

// A player's walk / run / town-walk animation rate, 1/256 frames a tick
// (FUN_00623f50 on a PlrMode +4 mode): FUN_006213d0's base, RN 0x65, WL and
// TW 0xd5 (AnimData's speed isn't read), x the walk % (velocitypercent +
// effective FRW, at least 25) / 100, clamped to 0..0x7fff.

// The client's player tick (FUN_00463390) steps WL / RN / TW by it
// (FUN_00623e00).
int moving_anim_rate(bool run, int walk_percent) { return moving_anim_rate_base(run ? 0x65 : 0xd5, walk_percent); }

int moving_anim_rate_base(int base, int walk_percent) {
    return std::clamp(base * std::max(walk_percent, 25) / 100, 0, 0x7fff);
}

// Ticks an attack animation of `frames` frames at AnimData `rate` takes with
// `ias` and weapon speed `wsm` (1.10): EIAS = effective IAS - WSM, clamped
// to -85..75; ticks = ceil(256 x frames / (rate x (100 + EIAS) / 100)).
int dual_wield_rate(int right_rate, int left_rate) { return (right_rate + left_rate) / 2 - right_rate; }   // cdq; sub; sar: toward 0

int attack_speed(int rate, int ias, int wsm, int sias) {
    const int eias = std::clamp(effective_speed(ias) - wsm + sias, -85, 75);
    return std::max(rate * (100 + eias) / 100, 1);
}

// FUN_00646170 (a player, its +0xc8 bit 3: a disguise held): the weapon FUN_00623990 gives
// (19 with none) times through FUN_0062a710, the class's own A1 with that weapon's IAS and WSM
// (FUN_0064f5b0 takes no disguise); a time below 1 gives 0. Else (+0x48 & ~0xff) / that,
// the signed dword over it, truncated (tools/emu/shifted_speed.py). +0x48 is still the mode
// it swings from: FUN_00624390 sets it after FUN_00623f50 has rated the new one (0x6244de,
// then 0x6244f4).
int shifted_attack_speed(std::int32_t frames_256, int weapon_frames) {
    if (weapon_frames < 1) return 0;
    return int(std::int64_t(frames_256 & ~0xff) / weapon_frames);
}

// The tick animation frame `frame` is reached on, counted from the tick a mode starts, when it starts on frame `start` and
// plays `speed` / 256 frames a tick: FUN_005539b0 files the strike there, max(1, ceil(256 (frame - start) / speed)), and the end of the swing
// (game.exe's floor for the end is 2 ticks: the two differ only when one tick covers the rest of the animation, no player record's case)
// (tools/emu/swing_start.py runs it).
int frame_tick(int frame, int start, int speed) {
    return std::max(1, (256 * (frame - start) + speed - 1) / speed);
}

// FUN_005539b0 walks the position at rate / 256 frames a tick: the end (type 1) is filed at least 2
// ticks on, the action (type 0) only on a tick before the end's unfloored one
// (tools/emu/mode_end.py, tests/mode_end_cases.inc).
int mode_end_tick(int frames, int rate) {
    return std::max(2, frame_tick(frames, 0, std::max(rate, 1)));
}

std::optional<int> mode_action_tick(int action, int frames, int rate) {
    if (action < 0) return std::nullopt;
    const int tick = frame_tick(action, 0, std::max(rate, 1));
    if (tick >= frame_tick(frames, 0, std::max(rate, 1))) return std::nullopt;
    return tick;
}

int attack_ticks(int frames, int rate, int ias, int wsm, int sias, int start) {
    return frame_tick(frames, start, attack_speed(rate, ias, wsm, sias));
}

int attack_action_tick(int action, int rate, int ias, int wsm, int sias, int start) {
    return frame_tick(action, start, attack_speed(rate, ias, wsm, sias));
}

// FUN_004a7340 / FUN_004a74a0's shared arithmetic (tools/emu/hit_chance.py runs the first): a
// negative defence moves to the rating's side and a negative rating to the defence's; both 0 is 100 %;
// else rating x 100 / (rating + defence), then x 2 x the attacker's level / (both levels), truncated
// (idiv); FUN_004a7340 and FUN_004a7180 (the be-hit's caller) hold it to 5..0x5f.
int panel_hit_chance(int rating, int defense, int attacker_level, int defender_level) {
    if (defense < 0) { rating -= defense; defense = 0; }
    if (rating < 0) { defense -= rating; rating = 0; }
    const int pct = rating == 0 && defense == 0 ? 100 : rating * 100 / (rating + defense);
    const int both = attacker_level + defender_level;
    const int result = both == 0 ? pct : attacker_level * pct * 2 / both;
    return std::clamp(result, 5, 0x5f);
}

int attack_start_frame(int player_class, std::string_view wclass) {
    if (player_class < 0 || std::size_t(player_class) >= 7) return 0;
    for (const auto& row : kAttackStart)
        if (row.wclass == wclass) return row.by_class[std::size_t(player_class)];
    return kAttackStart.front().by_class[std::size_t(player_class)];
}

// Frame count after a speed stat (FCR / FHR / FBR) shortens `base_frames`:
// E = 120 v / (120 + v); shown = ceil(base x 256 / (256 + floor(256 E / 100))).
// Emergent breakpoints — Sorc SC base 14 sweeps 14/13/12/11/10/9/8 at
// stat 0/9/20/37/63/105/200.
int speed_frames(int base_frames, int speed_stat) {
    if (base_frames <= 0 || speed_stat <= 0) return std::max(base_frames, 0);
    const int scaled = 256 * effective_speed(speed_stat) / 100;
    return (base_frames * 256 + 256 + scaled - 1) / (256 + scaled);
}

// The get-hit test on a landed hit (FUN_0057cb00, called by FUN_0057cee0 on
// result flag 4 unless the unit is stunned: the player branch at 0x57d37a,
// the monster's at 0x57d0c8). No get-hit for a frozen unit (state 1), a hit
// that is all poison (record [10] == [0x13]) or one under a point; else the
// divisor by the record's hit class, the jump table at 0x57cbf8: 8 for
// classes 2, 6, 10, 11; 32 for 4, 8; 64 for 5; 16 for 1, 3, 7, 9, 12 and any
// other value. FUN_0057ce30 fixes the class up first: 13 for none, and an
// element's bits (0x20 .. 0x50 when the record's fire, lightning, cold or
// poison is over 0) or a doubled hit's 0x10 (record flag 0x2000, 0x57b929: the
// mastery crit, critical strike or deadly strike roll of FUN_0057b7d0 landed)
// OR-ed in, which puts it past 12: a blow that carries an element divides by
// 16 whatever the weapon. Under max / d: none; under 2 max / d: a roll of 2 on
// the unit's seed (FUN_00472210) of 0 is none; then under 4 max / d: a roll of
// 4 of 0 is none; else a get-hit. So the bands: 37.5 % from max / d, 75 % from
// 2 max / d, sure from 4 max / d. A monster also needs MonStats2's GH mode
// (FUN_0046c140 bit 3), asked after the rolls (0x57cbda). Its oracle: tools/emu/hit_rule.py against test_combat --get-hit.
// `max_life` and `damage` in 256ths; `marked`: an element or a doubled hit.
int get_hit_divisor(int hit_class) {
    switch (hit_class) {
    case 2: case 6: case 10: case 11: return 8;
    case 4: case 8: return 32;
    case 5: return 64;
    default: return 16;
    }
}

bool get_hit(std::int64_t max_life, std::int64_t damage, int hit_class, bool marked, Rng& rng) {
    if (damage < 256) return false;
    const int divisor = marked ? 16 : get_hit_divisor(hit_class);
    if (damage < max_life / divisor) return false;
    if (damage < max_life / (divisor / 2) && rng(2) == 0) return false;
    if (damage < max_life / (divisor / 4) && rng(4) == 0) return false;
    return true;
}

// +0x54 is the missile's stat 327 damage_framerate, Missiles.txt DamageRate (FUN_0059fa30, copied
// by its hit FUN_005ad730): set only on the burners, so any other hit takes the flat whole.
int frame_rate_flat(int flat, int rate) {
    const int fine = flat * 256;
    return fine > 0 && rate > 0 ? mul_div(fine, rate, 0x400) : fine;
}

int resisted_fine(int fine, int res) {
    if (fine <= 0 || res >= 100) return 0;
    if (res == 0) return fine;
    return std::max(fine > 0x100000 ? int(std::uint32_t(fine / 100) * std::uint32_t(100 - res)) : int(std::int64_t(fine) * (100 - res) / 100), 0);
}

int reduce_fine_by(int fine, int percent, int flat_fine) {
    if (fine <= 0) return 0;
    fine -= flat_fine;
    if (fine > 0 && percent != 0) fine = mul_div(fine, 100 - std::clamp(percent, -100, 100), 100);
    return fine;
}

std::int64_t blow_absorbed(const StruckBlow& blow) {
    std::int64_t total = 0;
    for (const auto& part : blow.parts) total += part.took;
    return total;
}

// FUN_0057c6c0: FUN_0057c420 first, then the mana (FUN_0057aa60) and stamina (FUN_0057aaa0) off, under one point left none
// (0x57c879..0x57c889). FUN_0057c420 runs only with a life (+0x38) or mana (+0x3c) drain; for a monster striker
// (FUN_00645270 changes nothing for an unshifted one) on a player (no MonStats Drain: 'd', 100) the heal is the life drain
// up to the physical (+8, already cut to the target's life), the mana drain up to the target's mana and the stamina drain
// (+0x40) up to its stamina.
DrainHit drain_hit(std::int64_t physical, const StruckBlow& blow, std::int64_t mana, std::int64_t stamina) {
    DrainHit hit{ 0, mana, stamina };
    if (blow.life_drain_fine != 0 || blow.mana_drain_fine != 0)
        hit.heal = std::min<std::int64_t>(blow.life_drain_fine, physical) + std::min<std::int64_t>(blow.mana_drain_fine, mana)
                 + std::min<std::int64_t>(blow.stamina_drain_fine, stamina);
    for (auto [value, drained] : { std::pair{ &hit.mana, blow.mana_drain_fine }, std::pair{ &hit.stamina, blow.stamina_drain_fine } })
        if (drained > 0 && (*value -= drained) < 0x100) *value = 0;
    return hit;
}

std::int64_t physical_now(const StruckBlow& blow) {
    if (blow.raw < 0) return std::int64_t(blow.physical) * 256 + blow.frac;
    const std::int64_t fine = reduce_fine_signed(blow.raw, blow.pct, blow.flat);
    return blow.sum ? fine : std::max<std::int64_t>(fine, 0);
}

void store_total(StruckBlow& blow, std::int64_t total) {
    if (blow.sum || total < 0) blow.sum = int(total);
    total = std::max(total, std::int64_t(0));
    blow.damage = int(total >> 8);
    blow.frac = int(total & 255);
}

int cyclone_take(int& pool, int field) {
    if (field <= 0 || pool <= 0) return 0;
    const int cut = std::min(pool, field);
    pool -= cut;
    return cut;
}

// The gear's absorb of one elemental or magic field (FUN_0057bf10, which FUN_0057bf80 calls last unless the record ignores
// resistances, 0x57c027): the percent stat (142 / 144 / 146 / 148) at most 40 takes MulDiv(field, percent, 100) (a field under 0 is
// taken the same way, which moves it toward 0), then the flat stat (143 / 145 / 147 / 149, whole points << 8) takes at most what
// is left (a field under 0 is cleared to 0).

// tools/emu/gear_absorb.py runs it on game.exe.
int absorbed_fine(int field, int pct, int flat) {
    if (pct > 0) field -= mul_div(field, std::min(pct, 40), 100);
    if (flat > 0) field -= std::min(flat << 8, field);
    return field;
}

int elemental_fine(int field, int mdr_fine, int res, bool resist, int abs_pct, int abs_flat) {
    if (field <= 0) return 0;
    field -= mdr_fine;
    if (field > 0 && resist) field = resisted_fine(field, res);
    return absorbed_fine(field, abs_pct, abs_flat);
}

int elemental_took(int field, int mdr_fine, int res, bool resist, int abs_pct, int abs_flat) {
    return elemental_fine(field, mdr_fine, res, resist) - elemental_fine(field, mdr_fine, res, resist, abs_pct, abs_flat);
}

// FUN_0057a980: nothing when the amount is 0 or less or the unit is dead, else life = min(life +
// amount, max life) (a life over the max is brought down to it); the total then comes off, and one
// that leaves under 0x100 is 0 (dead; the later blows then heal nothing). One record at a time, in
// landing order, as game.exe applies them: the cap is hit per blow, so two blows in one frame are
// not one summed heal.
std::int64_t absorb_heal(std::span<const StruckBlow> blows, std::int64_t life, std::int64_t max_life) {
    std::int64_t healed = 0;
    for (const auto& blow : blows) {
        if (life < 0x100) break;
        if (const std::int64_t took = blow_absorbed(blow); took > 0) {
            const std::int64_t gain = std::min(life + took, max_life) - life;
            life += gain;
            healed += gain;
        }
        if (const std::int64_t total = blow_total(blow); total > 0) {
            life -= total;
            if (life < 0x100) life = 0;
        }
    }
    return healed;
}

void settle_blow(StruckBlow& blow, std::int64_t old) {
    if (blow.raw < 0) return;
    const std::int64_t fine = reduce_fine_signed(blow.raw, blow.pct, blow.flat);
    store_total(blow, blow_total(blow) + fine - old);
    blow.physical = int(std::max<std::int64_t>(fine, 0) >> 8);
}

// What an absorb left of an element's field (FUN_005c87a0, FUN_005ca6c0 write it back in the record): the next one's.
static void keep_field(StruckBlow::Part& part, int field) {
    part.raw = field >> 8;
    part.moved = field & 255;
}

// A state's absorb pool on the frame's blows: FUN_0057c1e0 raises state event 0xb
// (FUN_005c0c30, 0x57c2fc) on each record before it sums the total +0x4c, so the
// pool empties record by record in landing order and each blow loses only its own
// part: Bone Armor (FUN_005c6370) from the physical field, Cyclone Armor
// (FUN_005c87a0) from fire, cold, then lightning. A pool that outlasts the field
// takes the fraction too. Returns what the pool took, in 256ths of the unreduced
// field.

// A blow whose fire / lightning / cold went keeps its mark only by its poison
// (FUN_0057ce30 reads the fields after, in 256ths: under a point left of one still
// marks; tools/emu/hit_absorb.py). `pool` is in 256ths, as game.exe's stat is:
// Bone Armor subtracts it from the physical field BEFORE the defender's reduction
// (`raw`; a blow without one takes it from `physical` and `frac`), then the flat
// and percent reduction (reduce_fine) are put back on what is left, as game.exe
// does (absorb event 0xb at 0x57c2fc, the loop at 0x57c378). Its oracle for the
// pool in 256ths and the absorb before the reduction is
// tools/emu/monster_damage.py (sets absorb and both); tools/emu/hit_absorb.py runs
// a frame's records through either armor's pool and FUN_0057ce30's mark. Cyclone
// Armor works on each part's unresisted field (raw x 256) in 256ths and puts what
// is left back through the flat magic reduction and the resistance
// (elemental_fine); a blow with no parts (built by hand) loses whole points of its
// elemental total.
int absorb_blows(std::span<StruckBlow> blows, int& pool, bool elemental) {
    int taken = 0;
    for (auto& blow : blows) {
        if (elemental && std::ranges::any_of(std::array{ 0, 1, 2 }, [&](int type) { const auto& part = blow.parts[std::size_t(type)]; return part.raw > 0 || part.moved > 0; })) {
            std::int64_t total = blow_total(blow);
            for (const int type : { 0, 2, 1 }) {   // fire, cold, lightning
                auto& part = blow.parts[std::size_t(type)];
                const int field = part.raw * 256 + part.moved;   // the record's field: the roll and what a missile moved in
                const int cut = cyclone_take(pool, field);
                if (cut <= 0) continue;
                const int fine = elemental_fine(field - cut, blow.mdr * 256, part.res, true, part.abs_pct, part.abs_flat);
                part.took = elemental_took(field - cut, blow.mdr * 256, part.res, true, part.abs_pct, part.abs_flat);
                total += fine - part_fine(part);
                blow.elemental = std::max(blow.elemental + (std::max(fine, 0) >> 8) - part.dealt, 0);
                part.dealt = std::max(fine, 0) >> 8;
                part.fine = fine;
                keep_field(part, field - cut);
                taken += cut;
            }
            store_total(blow, total);
            // FUN_0057ce30 reads the fields in 256ths: a fire, lightning or cold field with under a point left still marks.
            const bool lit = std::ranges::any_of(std::array{ 0, 1, 2 }, [&](int type) { return part_fine(blow.parts[std::size_t(type)]) > 0; });
            if (!lit && !blow.poisoned) blow.marked = false;
            continue;
        }
        if (elemental) {
            const int cut = std::min({ pool >> 8, blow.elemental, blow.damage });
            if (cut <= 0) continue;
            blow.elemental -= cut; store_total(blow, blow_total(blow) - cut * 256); pool -= cut * 256; taken += cut * 256;
            if (blow.elemental <= 0 && !blow.poisoned) blow.marked = false;
            continue;
        }
        const std::int64_t before = physical_now(blow);
        if (blow.raw < 0) blow.raw = blow.physical * 256 + blow.frac;
        const int cut = std::min(pool, blow.raw);
        if (cut <= 0) continue;
        blow.raw -= cut;
        settle_blow(blow, before);
        pool -= cut; taken += cut;
    }
    return taken;
}

bool struck_big(std::span<const StruckBlow> blows, std::int64_t max_life, Rng& seed) {
    bool big = false;
    for (const auto& blow : blows)
        if (blow.landed && get_hit(max_life, (std::int64_t(blow.damage) << 8) + blow.frac, blow.hit_class, blow.marked, seed)) big = true;
    return big;
}

// The get-hit's animation rate, 1/256 frames a tick (FUN_00623f50's get-hit
// branch, 0x62409f..0x624385, a player's mode 4 or a monster's mode 3): the
// AnimData speed x (50 + the effective FHR, FUN_00621740's 120 v / (120 + v)
// of stat 99 for v != 0, truncated toward zero) / 100. Chill, attackrate and
// other_animrate aren't read there.

// Its multiply and divide are unsigned (0x62435c..0x624368), so a negative
// factor wraps and normally clamps to 0x7fff. At v = -120 game.exe's IDIV
// divides by zero; d2d leaves that v unchanged.
int get_hit_rate(int speed, int fhr) {
    const int recovery = fhr != 0 && fhr != -120 ? 120 * fhr / (120 + fhr) : fhr;
    const std::uint32_t product = std::uint32_t(speed) * std::uint32_t(50 + recovery);
    return int(std::min(product / 100, std::uint32_t{ 0x7fff }));
}

// How many server ticks the get-hit mode holds (FUN_005539b0, the mode's
// events, from FUN_0057fe30 / FUN_005a7c20): from frame 0 it adds the rate a
// tick while the frame stays under frames x 256, held such ticks, and queues
// the mode end (event 1: FUN_00581020 plays NU, a monster's FUN_005a8030) at
// the game frame + max(held, 1) + 1; a rate of 0 ends it the next frame. 11
// of 1.14d's 187 GH records have one (frame 0: BAGH 1HT / 2HS / 2HT / XBW,
// IP, SL, ...).

// Sorceress SOGHHTH (8 frames at 256): 16 / 15 / 14 / 13 / 12 / 11 / 10 / 9
// / 8 / 7 / 6 ticks at FHR 0 / 5 / 9 / 14 / 20 / 30 / 42 / 60 / 86 / 142 /
// 280. The record's own event frames (AnimData +0x10, read in the same loop)
// queue only type-0 events, never the end, and in a get-hit those do
// nothing: a player's (event table 0x6e1810 -> FUN_005811d0, mode 4's action
// 0x732c10[4] = FUN_0057fe20) returns 1, a monster's (mode 3's action
// FUN_005a6de0) drops the unit's type-0 events.
int get_hit_ticks(int frames, int speed, int fhr) {
    const int rate = get_hit_rate(speed, fhr);
    if (rate <= 0) return 1;
    const int held = frames > 0 ? (frames * 256 - 1) / rate : 0;
    return std::max(held, 1) + 1;
}

// The block animation's rate, 1/256 frames a tick (FUN_00623f50's block branch, 0x62403d..0x624084, a player's mode 9):
// the AnimData speed x (50 + the effective FBR, FUN_00621740's 120 v / (120 + v) of stat 102, + 50 with Holy Shield's
// state 0x65) / 100, at least 1. Its length is the get-hit's (FUN_005539b0): block_ticks. Negative FBR: not read (U).
int block_rate(int speed, int fbr, bool holy_shield) {
    return std::max(speed * (50 + effective_speed(fbr) + (holy_shield ? 50 : 0)) / 100, 1);
}

int block_ticks(int frames, int speed, int fbr, bool holy_shield) {
    const int held = frames > 0 ? (frames * 256 - 1) / block_rate(speed, fbr, holy_shield) : 0;
    return std::max(held, 1) + 1;
}

// The frame game.exe's client draws `tick` ticks into a get-hit (tick 0 the
// mode set): the client steps the unit's 8.8 frame position by its rate a
// tick while position + rate stays under frames x 256 (FUN_004b1280 on the
// monster mode table's get-hit row at 0x7252e0 + 3 x 12, [0, 1, 2]:
// FUN_006217c0's "over", else FUN_00623e00's step; a player's FUN_00463390
// at 0x463487 the same) and the draw shows position >> 8 (FUN_00621810), so
// the animation plays once at the get-hit rate and stands on its last stepped
// frame for the rest of the hold; it never loops. A rate of 0 stays on 0.
int get_hit_frame(int frames, int rate, int tick) {
    if (rate <= 0 || frames <= 0 || tick <= 0) return 0;
    const int held = (frames * 256 - 1) / rate;
    return std::min(tick, held) * rate / 256;
}

// A player's (FUN_00463390, row 4 of 0x711e00): get_hit_frame's stepping, but
// re-testing after the step the client's mode ends a tick before the server's
// event, `held` ticks after the mode was set: -1 from then (the client stands).
int player_get_hit_frame(int frames, int rate, int tick, int held) {
    return tick + 1 >= held ? -1 : get_hit_frame(frames, rate, tick);
}

int sequence_sias(bool use_attack_rate, std::string_view seqtrans) {
    return use_attack_rate && seqtrans != "SC" ? -kSequenceRatePenalty : 0;
}

// FUN_00623f50's last branch: stat 69 alone, 15..175 (tools/emu/leap_rate.py).
int other_rate_speed(int speed, int other_rate) {
    return std::clamp(speed * std::clamp(other_rate, 15, 175) / 100, 0, 0x7fff);
}

int cast_speed(int rate, int fcr) {
    return std::clamp(rate * std::min(100 + effective_speed(fcr), 175) / 100, 0, 0x7fff);
}

// FUN_00463390 asks FUN_006217c0 after each step whether `current + speed >=
// frames x 256`, so the last step is never taken: ceil(256 x frames / speed) - 1
// ticks, at least one (tools/emu/cast_rates.py runs game.exe's code for it).
int cast_ticks(int frames, int rate, int fcr) {
    if (frames <= 0) return 0;
    const int speed = std::max(cast_speed(rate, fcr), 1);
    return std::max((256 * frames + speed - 1) / speed - 1, 1);
}

// FUN_00621260 sets the countdown (+0x48) to the sequence's step count x 256
// (0x62129a) and the mode ends once it is <= 0: ceil(256 x steps / speed), with no
// step skipped as a plain cast's is, at the cast speed (FUN_006216e0 says yes for
// a mode 0x12 whose skill's +0x12 is 10).
int cast_sequence_ticks(int steps, int rate, int fcr) {
    if (steps <= 0) return 0;
    const int speed = std::max(cast_speed(rate, fcr), 1);
    return (256 * steps + speed - 1) / speed;
}

// The tick of a cast mode's action frame, counted from its start: the animation scheduler
// (FUN_005539b0) files the event on the first tick whose position (steps of the cast speed
// from 0) reaches the frame (tools/emu/cast_mana.py runs game.exe's code for it, V run, for the
// first Sorceress SC record only; other classes' SC records and A1-mode casts such as Magic Arrow
// are not in the oracle, U).
int cast_action_ticks(int frame, int rate, int fcr) {
    return std::max(256 * frame + std::max(cast_speed(rate, fcr), 1) - 1, 0) / std::max(cast_speed(rate, fcr), 1);
}

int open_wounds_fine(int clvl, bool special) {
    const int level = std::max(clvl, 1);
    const int bracket = level <= 15 ? 9 * (level - 1) : level <= 30 ? 126 + 18 * (level - 15) : level <= 45 ? 396 + 27 * (level - 30)
                      : level <= 60 ? 801 + 36 * (level - 45) : 1341 + 45 * (level - 60);
    return special ? (bracket + 40) / 2 : bracket + 40;
}

// Energy Shield on the frame's blows. The mana is drained field by field, record by record in
// landing order. The physical field is taken from `raw` as absorb_blows leaves it (Bone Armor
// first).

// FUN_005ca6c0 runs in state event 0xb, before the resistance pass (event 0xb is raised on each
// record BEFORE FUN_0057c1e0 reduces it), on the record's fields in the order of its table
// 0x6e30e0: physical (+8), fire (+0x10), lightning (+0x1c), cold (+0x24), magic (+0x20); poison is
// not in it. So the percent and the mana limit work on the UNRESISTED field and the resistance, the
// flat magic reduction and the physical reduction work on what is left: a field the shield took
// from is put back through them: the flat reduction first, then the resistance, a field under 0
// kept and summed (0057bf80). What a blow carries that no field accounts for (a record built
// without them: Corpse Explosion, a Fire Golem's burn) is taken from as it stands, as the shield
// used to take everything. The state cast later runs first (FUN_005c0ad0: Fight::absorb). Magic goes
// through the flat reduction and its own resistance (stat 0x25, FUN_0057be00's row 4) as the elements
// do. A field the shield did not touch keeps monster_blow's value, which has the same
// order (reduction, resistance, a negative kept in the total).
void energy_shield_blows(std::span<StruckBlow> blows, EnergyShield& shield) {
    constexpr std::array<int, 4> kElementOrder{ 0, 1, 2, 4 };
    for (auto& blow : blows) {
        const std::int64_t whole = blow_total(blow);
        std::int64_t total = whole;   // the record total (+0x4c) in 256ths: a field under 0 stays in it, the total is clamped once at the end
        const std::int64_t physical_before = physical_now(blow);
        const int physical_fine = blow.raw >= 0 ? blow.raw : blow.physical * 256 + blow.frac;
        std::int64_t accounted = physical_before;   // what the fields hold of the blow
        if (const int cut = shield.take(physical_fine); cut > 0) {
            blow.raw = physical_fine - cut;
            const int fine = reduce_fine_signed(blow.raw, blow.pct, blow.flat);
            total += fine - physical_before;
            blow.physical = std::max(fine, 0) >> 8;
        }
        for (const int type : kElementOrder) {
            auto& part = blow.parts[std::size_t(type)];
            const int field = std::max(part.raw, 0) * 256 + part.moved;   // under a point too (damage function 1's move)
            if (field <= 0) continue;
            accounted += part_fine(part);
            const int cut = shield.take(field);
            if (cut <= 0) continue;
            const int fine = elemental_fine(field - cut, blow.mdr * 256, part.res, true, part.abs_pct, part.abs_flat);
            part.took = elemental_took(field - cut, blow.mdr * 256, part.res, true, part.abs_pct, part.abs_flat);
            total += fine - part_fine(part);
            if (type != 4) {
                blow.elemental = std::max(blow.elemental + (std::max(fine, 0) >> 8) - part.dealt, 0);
                if (blow.elemental <= 0 && !blow.poisoned) blow.marked = false;
            }
            part.dealt = std::max(fine, 0) >> 8;
            part.fine = fine;
            keep_field(part, field - cut);
        }
        // The table's last three rows, the life, mana and stamina drains (+0x38, +0x3c, +0x40), flagged: only when no
        // player or hireling strikes, and only a monster's record carries them. The total (+0x4c) holds the life drain.
        accounted += blow.life_drain_fine;
        const int life_cut = shield.take(blow.life_drain_fine);
        blow.life_drain_fine -= life_cut;
        total -= life_cut;
        blow.mana_drain_fine -= shield.take(blow.mana_drain_fine);
        blow.stamina_drain_fine -= shield.take(blow.stamina_drain_fine);
        if (const std::int64_t loose = whole - accounted; loose > 0) total -= shield.take(int(std::min<std::int64_t>(loose, 0x7fffffff)));
        store_total(blow, total);
    }
}

// Static Field's record on one unit (FUN_005c96a0), in 256ths before the
// resistance, or -1 when it makes none. Life is the unit's in whole points
// (stat 6 >> 8): nothing under 1, nothing at or under floor % of its max
// life (DifficultyLevels StaticFieldMin, expansion games only), else pct %
// of it (MulDiv) leaving at least 1 point, then at least `low` (calc2).

// A negative lightning resistance is taken back out first (MulDiv(dmg,
// 100, 100 - res)), so it adds nothing once FUN_0057bf80 applies it.
// life_fine and max_fine are the unit's 256ths (stat 6 at 0x5c96c2, max
// life FUN_00625d10 at 0x5c96e1, each >> 8 there); res is the unit's own
// stat 0x29 (FUN_00625480 on FUN_0056c8e0's stat), as game.exe reads it
// here: the attacker's pierce comes off only in FUN_0057c6c0, after.
int static_field_fine(int life_fine, int max_fine, int pct, int low, int floor_pct, int res) {
    const int life = life_fine >> 8;
    if (life < 1) return -1;
    if (floor_pct != 0 && life <= mul_div(max_fine >> 8, floor_pct, 100)) return -1;
    int dmg = mul_div(life, pct, 100);
    if (life - dmg < 1) dmg = life - 1;
    dmg = std::max(dmg << 8, low);
    if (res < 0) dmg = mul_div(dmg, 100, 100 - res);
    return dmg;
}

// Corpse Explosion's blow (do 55, FUN_005c4df0): the corpse's life, a
// monster's FUN_006538a0 range at its level (stat 0xc) averaged, 256ths
// ((min + max) << 7, 0x5c4ecd); calc1..calc2 % of it (FUN_00483360 with
// the % as its value and the life as the times, 0x5c4f31 / 0x5c4f57: a life
// over 0x10000 is cut to hundredths first), the
// roll on the corpse's unit seed (+0x20, FUN_0045c3e0: high - low, none
// when that's 0); a corpse above the caster's level cut to clvl / its level.
int corpse_life_fine(const Monsters& monsters, int type, int difficulty, int level) {
    const auto ranges = monster_ranges(monsters, type, difficulty, level);
    return (ranges.min_hp + ranges.max_hp) << 7;
}

int corpse_blast_fine(int life_fine, int low_pct, int high_pct, Rng& corpse_seed, int corpse_level, int caster_level) {
    const int low = mul_div(low_pct, life_fine, 100), high = mul_div(high_pct, life_fine, 100);
    int fine = corpse_seed(high - low) + low;
    if (corpse_level != 0 && caster_level < corpse_level) fine = mul_div(fine, caster_level, corpse_level);
    return fine;
}

// calc3 % (0..100) of that blow goes to the skill's EType when it has one
// (FUN_0056c8e0), the rest stays physical (0x5c4fc2..0x5c503a): {physical,
// element}, 256ths.
std::pair<int, int> corpse_blast_split(int fine, int element_pct, bool elemental) {
    element_pct = std::min(std::max(element_pct, 0), 100);
    if (element_pct <= 0 || !elemental) return { fine, 0 };
    return { mul_div(fine, 100 - element_pct, 100), mul_div(fine, element_pct, 100) };
}

MonStats corpse_blast_record(const MonStats& caster, int phys_fine, int fire_fine, bool in_reach) {
    MonStats record = caster;
    record.a1_min = record.a1_max = in_reach ? phys_fine >> 8 : 0;
    for (auto& element : record.elements) element = {};
    record.elements[0] = { 0, 100, fire_fine >> 8, fire_fine >> 8, 0, "A1" };   // El type 0: fire
    return record;
}

MissileDamage influenced(MissileDamage damage, int influence) {
    if (influence == 0) return damage;
    damage.elo = mul_div(damage.elo, 100 + influence, 100);
    damage.ehi = mul_div(damage.ehi, 100 + influence, 100);
    return damage;
}

Blow missile_blow(const MissileDamage& damage, const Target& target, const std::array<int, 4>& pierce, Rng& rng,
                  const Blow& with, MissileRoll* shared) {
    Blow blow = with;   // the record it changes and returns
    // A player struck: FUN_0057c1e0 reduces each field of the record once (FUN_0057bf80), the flat damage reduction off the
    // physical and the magic damage reduction off fire, lightning, cold and magic, a field under 0 summed into the total
    // (`sum`), which is clamped at 0057c852 with the crush (FUN_005bffc0) apart from it.
    const bool player = target.unit_type == 0;
    std::int64_t record = blow.sum.value_or((std::int64_t(blow.damage) << 8) + blow.frac - blow.crush_fine);
    const auto store = [&] {
        if (!player) return;
        blow.sum = int(record);
        const std::int64_t total = std::max<std::int64_t>(record, 0) + blow.crush_fine;
        blow.damage = int(total >> 8);
        blow.frac = int(total & 255);
    };
    if (damage.phys_hi > 0) {
        // FUN_005a89a0 rolls the physical in 256ths and FUN_0057bf80 resists that fine
        // value, the life stat takes it as is: keep the part under a point in Blow::frac
        // as the element below does.
        // The lower end + rand(the gap): the top is never rolled (FUN_005a89a0 0x5a89e8..0x5a89fd, a skill's
        // own FUN_0056e170 0x56e1c1).
        const int phys_low = std::min(damage.phys_lo, damage.phys_hi), phys_high = std::max(damage.phys_lo, damage.phys_hi);
        const int roll = shared && shared->phys >= 0 ? shared->phys : phys_low + rng(phys_high - phys_low);
        if (shared) shared->phys = roll;
        blow.phys += roll >> 8;
        if (player) {
            // One physical field: the weapon's share already in it (player_blow's raw) and the row's, reduced together.
            const bool shared_field = blow.phys_raw_fine >= 0;
            const int raw = (shared_field ? blow.phys_raw_fine : 0) + int(target.paired(roll));
            const int signed_fine = target.dr_flat > 0 ? reduce_fine_signed(raw, target.res[0], target.dr_flat) : resisted_fine(raw, target.res[0]);
            record += signed_fine - (shared_field ? blow.phys_fine : 0);
            blow.phys_raw_fine = raw;
            blow.phys_fine = signed_fine;
            store();
        } else {
            // FUN_0057be00 floors a monster's resistance at -100 (no upper cap but the immunity at 100).
            const int fine = resisted_fine(int(target.paired(roll)), std::max(target.res[0], -100));
            blow.damage += fine >> 8;
            blow.frac += fine & 255;
            blow.phys_fine += fine;
        }
    }
    if (damage.etype < 0 || damage.etype > 5 || damage.ehi <= 0) return blow;
    static constexpr int kRes[5] = { 2, 3, 4, 5, 1 };             // element -> Target::res index
    // FUN_005a8910: nothing unless both ends are over 0, then min + rand(max -
    // min) on the missile's seed: the max itself is never rolled.
    const int low = std::min(damage.elo, damage.ehi), high = std::max(damage.elo, damage.ehi);
    const int roll = shared && shared->element >= 0 ? shared->element : low > 0 ? low + rng(high - low) : 0;
    if (shared) shared->element = roll;
    // FUN_005ad2f0: after the roll, MulDiv(roll, dParam, 100) more for each class the monster is in.
    // Magic only (etype 4; the one row with pSrvDmgFunc 5 is the hammer): for poison the base is
    // the roll x 25 (0x5a8e1a), which this does not model. game.exe rolls the hit twice from the
    // missile's seed (the record, then FUN_005a8c70 inside this function); d2d draws from one
    // shared fight stream, so the distribution is the same.
    const int rolled = int(target.paired(roll + (target.undead && damage.undead_pct > 0 ? mul_div(roll, damage.undead_pct, 100) : 0)
                                              + (target.demon && damage.demon_pct > 0 ? mul_div(roll, damage.demon_pct, 100) : 0)));
    if (damage.etype == 5) { blow.stun_ticks = std::max(blow.stun_ticks, std::min(damage.elen, 250)); return blow; }
    int res = target.res[std::size_t(kRes[damage.etype])];
    if (damage.etype < 4 && res < 100) res -= pierce[std::size_t(damage.etype)];
    res = std::max(res, -100);   // FUN_0057be00 also floors magic, which has no pierce stat.
    if (damage.etype == 3) {
        blow.poison += resisted(int(std::int64_t(rolled) * std::max(damage.elen, 1) >> 8), res);
        blow.poison_ticks = std::max(blow.poison_ticks, std::max(damage.elen, 1));
        blow.elemental = blow.elemental || resisted_fine(rolled, res) > 0;   // the record's poison field (per tick, 256ths) is tested as the others are
        return blow;
    }
    // FUN_005a89a0 rolls the element in 256ths, the resistance applies to
    // that fine value (FUN_0057bf80) and the life stat (6) takes it as is
    // (0057c852): keep the part under one point in `frac`. On a player the
    // owner's share of the same element (player_blow's, elem_raw_fine) is in
    // that field already: FUN_0057c1e0 reduces the sum once, so the magic
    // damage reduction comes off once.
    const auto element = std::size_t(damage.etype);
    const bool kept = player && blow.elem_raw_fine[element] >= 0;
    const int field = (kept ? blow.elem_raw_fine[element] : 0) + rolled;
    const int fine = player ? elemental_fine(field, target.mdr << 8, res, true, target.absorb_pct[element], target.absorb_flat[element]) : resisted_fine(rolled, res);
    blow.elemental = blow.elemental || (fine > 0 && damage.etype != 4);   // the record's element is in 256ths (over 0)
    if (player) {
        record += fine - (kept ? blow.elem_fine[element] : 0);
        blow.elem_raw_fine[element] = field;
        blow.elem_fine[element] = fine;
        blow.elem_took[element] = elemental_took(field, target.mdr << 8, res, true, target.absorb_pct[element], target.absorb_flat[element]);
        store();
    } else {
        blow.damage += fine >> 8;
        blow.frac += fine & 255;
    }
    if (damage.etype == 2) blow.chill_ticks = std::max(blow.chill_ticks, resisted(cold_protected(damage.elen, target), res));
    return blow;
}

// FUN_005aa8b0 writes its length into the filled record (FUN_005a8f20) before the area's units take it, and
// FUN_0057c6c0 hands each field on alone: +0x44 to the stun (FUN_0057aae0), +0x30 to the chill (FUN_0057af80,
// no test on the cold, resisted as missile_blow's), +0x34 to the freeze (Fight::freeze_on). The poison's +0x2c
// runs only with a rate (+0x28, FUN_0057ac50): Fight puts it on the element before the roll. The burn's +0x18
// does nothing: FUN_0057add0 needs burn damage (+0x14), which no 1.14d table gives (missile_record).
void record_lengths(Blow& blow, int chill, int stun, const Target& target, int cold_pierce) {
    if (!blow.hit) return;
    if (chill > 0) blow.chill_ticks = struck_cold_length(chill, target, cold_pierce);
    if (stun > 0) blow.stun_ticks = stun;
}

// FUN_0057c1e0 runs FUN_0057c140 before the resistances: with either cold length over 0, stat 153 (cannot be
// frozen) zeroes both, else 118 (half freeze duration) halves both. No monster carries either stat.
int cold_protected(int length, const Target& target) {
    return target.cannot_freeze ? 0 : target.half_freeze ? length / 2 : length;
}

int struck_cold_length(int length, const Target& target, int cold_pierce) {
    length = cold_protected(length, target);
    int res = target.res[4];
    if (res < 100) res -= cold_pierce;
    return resisted(length, std::max(res, -100));
}

Freeze monster_freeze(int length, const Target& target, int cold_pierce, bool special, int cold_effect, int divisor) {
    int res = target.res[4];
    if (res < 100) res = std::max(res - cold_pierce, -100);
    const int resisted_length = resisted(length, res);
    if (resisted_length <= 0) return {};
    if (special) return { .chill_ticks = resisted_length };
    if (cold_effect >= 0 || divisor == 0) return {};
    return { .freeze_ticks = resisted_length / divisor };
}

// A player's leech of a blow (FUN_0057c6c0 0x57c7f8 -> FUN_0057c420), in 256ths: the physical (record +8, after
// resistance) is cut to the target's life; the steal % is shifted left 6 and divided by the difficulty's
// LifeStealDivisor / ManaStealDivisor (whole division); then MulDiv by the physical over 100, MulDiv by the
// monster's Drain over 100 (skipped at 100), and / 64 toward zero. A Drain of 0 or less takes nothing.
int leech_fine(int physical_fine, const Target& target, int steal, int divisor) {
    if (target.drain <= 0 || steal == 0) return 0;
    const int life = target.life_fine >= 0 ? target.life_fine : target.hit_points * 256;
    const int physical = std::min(physical_fine, life);
    const int per = (steal << 6) / std::max(divisor, 1);
    if (per == 0 || physical <= 0) return 0;
    int amount = mul_div(physical, per, 100);
    if (target.drain != 100) amount = mul_div(amount, target.drain, 100);
    return amount / 64;
}

// FUN_0057b7d0 for a player (or an alignment 2 unit, FUN_006259b0) against a monster, before FUN_0057b420: the
// record's enhanced damage (+0xc) takes the unit's stat 121 against a demon when it is over 0 (0x57b857..0x57b86f),
// then FUN_0057b660's against the undead: 50 with a Blunt weapon plus stat 122, when that sum is over 0. A merc or a
// Shadow is not excluded here.
int melee_record_pct(const Fighter& fighter, const Target& target, const Swing& swing) {
    const int demon_bonus = target.demon ? std::max(fighter.demon_pct, 0) : 0;
    const int undead_bonus = target.undead ? std::max((fighter.blunt ? 50 : 0) + fighter.undead_pct, 0) : 0;
    return swing.ed_pct + demon_bonus + undead_bonus;
}

// FUN_0057b420's percents: the record's, stat 25, strength and dexterity and the mastery in one sum, at least -90
// (0x57b5a8); then stat 18 joins it for the low end and stat 17 for the high one (0x57b504..0x57b5da), after that
// floor. A weapon's own two stay on the weapon (op 13), so these are the rest of the gear's: Fortitude's in armor.
// Smite's on the shield too. tools/emu/melee_build.py.
std::pair<std::int64_t, std::int64_t> melee_physical(std::int64_t low, std::int64_t high, std::int64_t pct, int min_pct, int max_pct) {
    const std::int64_t whole = std::max<std::int64_t>(pct, -90);
    return { low + low * (whole + min_pct) / 100, high + high * (whole + max_pct) / 100 };
}

// A missile's record (FUN_0064b860) from its owner's weapon: stats 21 / 22 x 256 x SrcDamage / 128 toward zero
// (0x64bc43..0x64bc67, only the weapon's part), + the row's own physical (FUN_0064af20 / FUN_0064aff0, 0x64bdf7).
// Its +0x78 (0x64bdc2..0x64bddc): the unit's stat 25, the mastery % and the str / dex bonus (d2d: phys_pct), + the
// missile's stat 25 (ed_pct) + the larger of the unit's stats 18 / 17, at least -90. Its +0x6c is the unit's stat
// 121 and +0x70 its stat 122, + 50 with a Blunt weapon (FUN_00629bb0 type 0x39, 0x64bbf9). FUN_0064ac60 puts them
// on the missile as stats 21 / 22 / 25 / 121 / 122. The hit (FUN_005a89a0, 0x5a89bf..0x5a89fd) rolls the lower
// end + rand(the gap) on the missile's seed, the ends swapped when the min is the larger, none unless both are over
// 0; then its % (0x5a8b09..0x5a8bde): stat 25, + 121 against a demon, + 122 against the undead (no floor of its own),
// at least -90. SrcDamage 0 takes none of the unit's (0x64bcfe).
// A row with Half2HSrc (Missiles.txt +4 bit 14, the loader's field at 0x662b8a; the test is byte +5 & the mask
// 0x6ce280 holds, 0x40) shot with a two-hander in hand (FUN_006289c0 on the unit's weapon, 0x64bb09) halves the
// SrcDamage first, toward zero (0x64bb12..0x64bb1a): Blade Fury's, Blade Sentinel's and Blade Shield's rows.
// tools/emu/half_2h_src.py runs it.
// The attacker's stat 0xb4 (ItemStatCost row 180, damage_vs_montype) % against a monster of its layer's MonType
// (FUN_005a89a0 0x5a8b8e..0x5a8bd4: FUN_0057a830(layer, MonStats +0x1c); melee's FUN_0057b6a0 too) isn't here:
// only Properties.txt's dmg-mon% sets it, and no 1.14d UniqueItems, SetItems, Sets, Runes, MagicPrefix,
// MagicSuffix, Automagic, Gems, CubeMain, MonProp, MonUMod, States, Skills or Hireling row uses it. The row's
// +0x12e (SrcMissDmg) branch (0x64bd07), the parent missile's damage, is only viper_poisjavcloud's (Missiles.txt
// row 649, 128): a monster missile's trail's (missiles_update). The halved value also scales the owner's elemental share
// (missile_owner_share). phys_lo / phys_hi carry stat 111
// and make_fighter's floors (at least a point; phys_pct at least -90 before the missile's terms join).
namespace {
int missile_srcdam(const Fighter& fighter, const Swing& swing) {
    return swing.half_2h_src && fighter.two_handed ? swing.srcdam / 2 : swing.srcdam;
}
}  // namespace

MissilePhysical missile_physical(const Fighter& fighter, const Target& target, const Swing& swing) {
    MissilePhysical physical;
    std::int64_t low = swing.row_lo, high = swing.row_hi;
    int record_pct = swing.ed_pct, demon_pct = 0, undead_pct = 0;
    const int srcdam = missile_srcdam(fighter, swing);
    if (swing.srcdam > 0) {                  // tested before the halving (0x64ba8f); 0x64bc43 scales by the halved one
        low += std::int64_t(fighter.phys_lo) * srcdam / 128;
        high += std::int64_t(fighter.phys_hi) * srcdam / 128;
        record_pct += fighter.phys_pct + std::max(fighter.unit_min_pct, fighter.unit_max_pct);
        demon_pct = fighter.demon_pct;
        undead_pct = fighter.undead_pct + (fighter.blunt ? 50 : 0);
    }
    physical.record_pct = std::max(record_pct, -90);
    physical.hit_pct = std::max(physical.record_pct + (target.demon ? demon_pct : 0) + (target.undead ? undead_pct : 0), -90);
    if (low > 0 && high > 0) {
        physical.low = std::min(low, high);
        physical.high = std::max(low, high);
    }
    return physical;
}

// FUN_0064b860 0x64bebe..0x64bedf: with the SrcDamage after Half2HSrc (ESI, [EBP-0xc]) not 0, the record takes
// the owner's stats (FUN_0064a930) and FUN_0064aa60 scales them by it / 128 toward zero, unless it is 128: fire,
// lightning, magic and cold min / max (+0xc..+0x2c), cold length (+0x30), poison min / max (+0x34, +0x38),
// stat 0x146 (+0x40), life and mana drain (+0x44, +0x4c) and +0x60..+0x68; poison length (+0x3c) isn't.
// tools/emu/missile_owner_share.py runs it. The elements and lengths go through missile_record (its
// 256ths, the poison a frame); the share keeps the leech.
Fighter missile_owner_share(const Fighter& fighter, const Swing& swing) {
    Fighter share = fighter;
    const int srcdam = missile_srcdam(fighter, swing);
    if (srcdam == 128) return share;
    const auto scale = [srcdam](int value) { return int(std::int64_t(value) * srcdam / 128); };
    for (auto& [low, high] : share.elem) {
        low = scale(low);
        high = scale(high);
    }
    share.cold_len = scale(share.cold_len);
    share.life_steal = scale(share.life_steal);
    share.mana_steal = scale(share.mana_steal);
    return share;
}

// FUN_0064b860's switch on the skill's EType puts its element in the record's field (fire +0xc / +0x10,
// lightning +0x18 / +0x1c, magic +0x20 / +0x24, cold +0x28 / +0x2c and length +0x30, poison +0x34 /
// +0x38 and length +0x3c); FUN_0064a930 adds the owner's stats 0x30..0x37 << 8, 0x38 cold length, 0x39 /
// 0x3a as they are, and 0x65 when over 0 else 0x3b to the poison length and 0x146 (poison_count) to +0x40;
// FUN_0064aa60 (SrcDamage not 128) takes each but the poison length x SrcDamage / 128 toward zero. The
// record's +0x60 / +0x64 / +0x68 take stats 0x13c / 0x13d / 0x13b (burningmin / max, firelength): no 1.14d
// table sets them (ItemStatCost alone names them), so the hit's burn ([5], [6]) is always 0.
MissileRecord missile_record(const MissileDamage& skill, const Fighter& owner, int srcdam) {
    MissileRecord record;
    for (std::size_t element = 0; element < record.fine.size(); ++element) {
        const auto [low, high] = owner.elem_stats[element];
        record.fine[element] = element == 3 ? std::pair{ low, high } : std::pair{ low << 8, high << 8 };
    }
    record.cold_len = owner.cold_len;
    record.poison_len = owner.record_poison_len;
    record.poison_count = owner.record_poison_count;
    if (skill.etype >= 0 && skill.etype < 5) {
        record.fine[std::size_t(skill.etype)].first += skill.elo;
        record.fine[std::size_t(skill.etype)].second += skill.ehi;
        if (skill.etype == 2) record.cold_len += skill.elen;
        if (skill.etype == 3) record.poison_len += skill.elen;
    }
    if (srcdam != 128) {
        const auto scale = [srcdam](int value) { return int(std::int64_t(value) * srcdam / 128); };
        for (auto& [low, high] : record.fine) { low = scale(low); high = scale(high); }
        record.cold_len = scale(record.cold_len);
        record.poison_count = scale(record.poison_count);   // +0x40 is in FUN_0064aa60's list (missile_owner_share.py)
    }
    return record;
}

// FUN_005cedc0's loop over the six aurastats (0x5cee60..0x5cef8d): a zero value or a stat id not over 0
// is skipped; a stat goes on the state's list by FUN_00627150 (a set: the later of two writes stays), 0x43
// and 0x44 first raised to FUN_0057af30's cold effect (0x5cef02..0x5cef16), 0x44 written as 0x45 too
// (0x5cef31). tools/emu/aura_list.py runs it. Its stat 0x6e (FUN_005cec90) and an ItemStatCost flag 0x10
// stat (the unit's own stat, to its max: Prayer's life, Fight::aura_pulse) take their own paths.
std::vector<std::pair<int, int>> aura_list(std::span<const int> stats, std::span<const int> values, int cold_floor) {
    std::vector<std::pair<int, int>> list;
    const auto put = [&](int stat, int value) {
        const auto found = std::ranges::find(list, stat, &std::pair<int, int>::first);
        if (found == list.end()) list.emplace_back(stat, value);
        else found->second = value;
    };
    for (std::size_t slot = 0; slot < std::min(stats.size(), values.size()); ++slot) {
        const int stat = stats[slot];
        int value = values[slot];
        if (value == 0 || stat <= 0) continue;
        if (stat == 0x43 || stat == 0x44) value = std::max(value, cold_floor);
        put(stat, value);
        if (stat == 0x44) put(0x45, value);
    }
    return list;
}

// FUN_005a89a0 (0x5a8be3..0x5a8bff): the roll x the hit's % / 100 toward zero, + the roll; a crit doubles it after.
std::int64_t missile_scaled(std::int64_t roll, int pct) {
    return roll * pct / 100 + roll;
}

// FUN_0064b860 adds the missile's own physical, a skill's (d2d_skills_skill_phys / FUN_00647d00) or the row's
// (FUN_0064af20 / FUN_0064aff0), to the weapon's share in the record (0x64bdf7) for every missile; FUN_005a89a0
// rolls the whole once, so the crit, the hit's % and stat 121 take that part too.
void row_into_record(MissileDamage& damage, Swing& swing) {
    swing.row_lo += damage.phys_lo;
    swing.row_hi += damage.phys_hi;
    damage.phys_lo = damage.phys_hi = 0;
}

// FUN_0064a850 (ESI the caster, the weapon on the stack; FUN_0064b860 at 0x64bad1 for a missile taking
// the weapon's damage, at 0x64bd15 without one): critical strike's % 100 on the caster's seed whatever
// the stat, then deadly strike's when it isn't 0, then FUN_00645830's mastery crit with a weapon; any passes.
bool missile_crit(Rng& caster, int critical, int deadly, int mastery) {
    if (int(caster.next() % 100) < critical) return true;
    if (deadly != 0 && int(caster.next() % 100) < deadly) return true;
    return mastery != 0 && int(caster.next() % 100) < mastery;
}

// FUN_0057c1e0: a monster struck that's undead with 0x100, a demon with 0x200, or neither with 0x400, or any other
// unit with 0x400, passes FUN_0057bf80 its bypass: no flat cut nor absorb, and a resistance over 0 counts as none.
Target bypassed(const Target& target, int bypass) {
    const bool bypasses = target.unit_type != 1 ? (bypass & 0x400) != 0
                                          : (target.undead && (bypass & 0x100)) || (target.demon && (bypass & 0x200)) || (!target.undead && !target.demon && (bypass & 0x400));
    if (!bypasses) return target;
    Target out = target;
    for (auto& res : out.res) res = std::min(res, 0);
    return out;
}

// A player's blow: melee's record (FUN_0057b7d0 -> FUN_0057b420), a missile's from its record
// at the hit (FUN_0064b860 -> FUN_005a89a0): the roll, the %, the crit, the blow's events. A missile's
// gear elements and leech are the owner's share (missile_owner_share).
Target player_target(const Fighter& defender, int level, std::int64_t life_fine, bool moving, bool running) {
    Target target;
    target.unit_type = 0;
    target.level = std::max(level, 1);
    target.life_fine = int(std::clamp<std::int64_t>(life_fine, 0, std::numeric_limits<int>::max()));
    target.hit_points = target.max_hp = std::max(target.life_fine >> 8, 1);
    target.armor_class = defender.defense;
    target.block = defender.block;
    target.res = { defender.dr_pct, defender.res_magic, defender.res[0], defender.res[1], defender.res[2], defender.res[3] };
    target.crush_divisor = 10;
    target.pair_pct = 17;
    target.def_melee = defender.def_melee;
    target.def_missile = defender.def_missile;
    target.weapon_block = defender.weapon_block;
    target.dodge = defender.dodge;
    target.avoid = defender.avoid;
    target.evade = defender.evade;
    target.dr_flat = defender.dr_flat;
    target.mdr = defender.mdr;
    target.absorb_pct = defender.absorb_pct;
    target.absorb_flat = defender.absorb_flat;
    target.moving = moving || running;
    target.running = running;
    target.cannot_freeze = defender.cannot_freeze;
    target.half_freeze = defender.half_freeze;
    return target;
}

// FUN_005cfd20 (Vengeance's start FUN_005cfe10 calls it after the physical, FUN_0057b420; the swing's flag
// Swing::vengeance): with a weapon (FUN_00535bc0) stats 21 / 22, or 23 / 24 when FUN_0063d340 says two-handed (2); without one 21 at least 1
// and 22 at least 2. Each x 256, the low at least 0x100, the
// high above the low (else the low + 0x100), then low + rand(high - low) on the unit's seed (+0x20).
// tools/emu/vengeance.py runs it against game.exe (tests/test_vengeance.cpp).
int vengeance_base(bool armed, int low_stat, int high_stat, Rng& seed) {
    if (!armed) { low_stat = std::max(low_stat, 1); high_stat = std::max(high_stat, 2); }
    auto low = int(std::uint32_t(low_stat) << 8), high = int(std::uint32_t(high_stat) << 8);
    if (low < 1) low = 0x100;
    if (high <= low) high = int(std::uint32_t(low) + 0x100u);
    return int(std::uint32_t(low) + std::uint32_t(seed(int(std::uint32_t(high) - std::uint32_t(low)))));
}

// FUN_005cfe10: an element's % (calc1 fire +0x138, calc2 cold +0x13c, calc3 lightning +0x140), when both
// it and its mastery (stat 329 fire, 331 cold, 330 lightning) are non-zero, + MulDiv(pct, mastery, 100)
// (FUN_00483360). player_blow puts MulDiv(base, pct, 100) in the record's field (+0x10, +0x24, +0x1c).
int vengeance_pct(int pct, int mastery) {
    return pct != 0 && mastery != 0 ? int(std::uint32_t(pct) + std::uint32_t(mul_div(pct, mastery, 100))) : pct;
}

// Vengeance's record carries ELen in +0x30 (FUN_005cfe10, 0x5cffd4); FUN_0057b7d0 adds the gear's stat 56 x SrcDam /
// 128 (toward zero) when the record's cold (+0x24: the share and the gear's roll, 256ths) is over 0 (0x57bbf1..
// 0x57bc0d). tools/emu/vengeance_chill.py runs it against game.exe (tests/test_vengeance.cpp).
int vengeance_chill_length(int elen, int cold_fine, int gear_len, int srcdam) {
    return elen + (cold_fine > 0 ? gear_len * srcdam / 128 : 0);
}

// FUN_005c2ff0, called with the caster by Raise's do (FUN_005c4b00, 0x5c4b3a: once the corpse passes FUN_00645510)
// and Revive's (FUN_005c56c0, 0x5c5751: once it passes FUN_005c3300): a player of class 3 only (0x5c3000..0x5c3009);
// a record with flags | 0x1000, +4 | 4, +8 = +0x4c = max life / 8 toward zero, to FUN_0057c6c0(game, caster; caster,
// 0, record): its 0 skips FUN_0057c1e0 (0x57c793), so no reduction; in a town room a player's record takes nothing
// (0x57c709..0x57c732), else life -= +0x4c (0x57c852). tools/emu/paladin_raise_hit.py runs FUN_005c2ff0
// (tests/game/test_paladin_raise_hit.cpp).
std::optional<int> raise_self_hit_fine(bool player, int cls, int max_life_fine) {
    if (!player || cls != d2d::d2s::kPaladin) return std::nullopt;
    return max_life_fine / 8;
}

// FUN_0057c1e0 takes FUN_0057c060's pair share (17 a player struck by a player or a hireling, 25 a hireling by a
// hireling, a boss by a hireling the difficulty's HireableBossDamagePercent) on each field over 0 with FUN_00483360
// (0x57c2aa..0x57c2d4). tools/emu/thorns_aura.py runs it.
int pair_fine(int field, int pct) {
    return field > 0 && pct != 100 ? mul_div(field, pct, 100) : field;
}

Blow disease_blow(std::pair<int, int> poison, int length, const Target& target, Rng& caster) {
    Blow blow{ .hit = true };
    const int rolled = poison.first + caster(poison.second - poison.first);
    blow.poison_ticks = std::max(length, 10);
    blow.poison = resisted(int(target.paired(rolled) * blow.poison_ticks >> 8), target.res[5]);
    blow.elemental = blow.poison > 0;
    return blow;
}

// FUN_0057c6c0 as a hit record resolves: the wearer's event 5 / 6 hooks run in the order FUN_005c0c30 walks them, each its
// handler's draw on the wearer's seed (roll_hit_hooks): Crushing Blow and Open Wounds here, the freeze's and Howl's
// draws kept for Fight::land, a skill on hit cast in its place (Fighter::skill_hook: FUN_005c0470 casts before it
// returns, so Crushing Blow, FUN_005bffc0, older than it reads the life the cast left); then the leech. FUN_0057dbf0 only stores the record: a stored one (Swing::stored)
// comes here from FUN_0057d4f0, past its reach check (FUN_00622c40), so one dropped before that draws nothing.
// FUN_0057c6c0 returns before the walk for a unit that is no foe of the striker's (FUN_00554200, 0x57c6d5..0x57c6f5).
// A hook the order lacks (gear that went on without its hook) rolls after them, as before; PvP rolls no freeze, Howl or
// skill on hit (d2d applies none on a player).
void strike_hooks(Blow& blow, const Fighter& fighter, const Target& struck, int clvl, Rng& rng) {
    if (!blow.hit || !struck.takes_blow) return;
    const bool player = struck.unit_type == 0;
    int life_fine = struck.life_fine >= 0 ? struck.life_fine : struck.hit_points * 256;   // as the walk leaves it, the crush aside
    int crush_life = life_fine;                                                           // as Crushing Blow's hook finds it
    if (fighter.hit_events && !fighter.hook_order.empty()) {
        std::vector<ItemHook> steps;
        for (auto hook : fighter.hook_order) {
            switch (hook.stat) {
            case kStatCrushingBlow: hook.value = fighter.crushing; break;
            case kStatOpenWounds: hook.value = fighter.open_wounds; break;
            case kStatFreeze: hook.value = player ? 0 : fighter.item_freeze; break;
            case kStatHowl: hook.value = player ? 0 : fighter.item_howl; break;
            case kStatSkillOnHit: if (player) hook.value = 0; break;
            default: continue;
            }
            steps.push_back(hook);
        }
        const auto crush_place = std::ranges::find(steps, kStatCrushingBlow, &ItemHook::stat) - steps.begin();
        SkillHook cast;
        if (fighter.skill_hook)
            cast = [&](const ItemHook& hook, int roll) {
                life_fine = std::max(fighter.skill_hook(hook, roll), 0);
                if (&hook - steps.data() < crush_place) crush_life = life_fine;
            };
        blow.hook_rolls = roll_hit_hooks(steps, { .missile = blow.missile, .monster = !player, .special = struck.special, .wearer_level = clvl, .other_level = struck.level }, rng, cast);
    }
    const auto rolled = [&](int stat, int chance) {
        const auto* done = rolled_hook(blow.hook_rolls, stat);
        return done ? done->result > 0 : chance > 0 && rng(100) < chance;
    };
    // Crushing Blow (FUN_005bffc0, before LAB_0057c852 takes the hit's damage): the life the target has BEFORE the hit, in
    // 256ths, / the divisor, less the raw damage resist's share (100 at most, none at 0 or less: not resisted's).
    int crushing_fine = 0;
    if (rolled(kStatCrushingBlow, fighter.crushing)) {
        blow.crushing = true;
        crushing_fine = crush_life / (struck.crush_divisor * (blow.missile ? 2 : 1));
        // The unit's own damage resist: FUN_005bffc0 runs apart from FUN_0057c1e0, so no bypass (`struck`, unbypassed).
        if (struck.res[0] > 0) crushing_fine -= mul_div(crushing_fine, std::min(struck.res[0], 100), 100);
    }
    // The leech cuts the physical to the life the crush left: FUN_0057c6c0 reads stat 6 at 0x57c7f8, after the strike events.
    Target after_crush = struck;
    after_crush.life_fine = std::max(life_fine - crushing_fine, 0);
    const int fine = std::max(blow.phys_fine, 0);
    blow.life = leech_fine(fine, after_crush, fighter.life_steal, struck.life_steal_divisor);
    blow.mana = leech_fine(fine, after_crush, fighter.mana_steal, struck.mana_steal_divisor);
    blow.bleed = rolled(kStatOpenWounds, fighter.open_wounds);
    if (blow.bleed) blow.bleed_fine = open_wounds_fine(clvl, struck.special);
    const std::int64_t total = (std::int64_t(blow.damage) << 8) + blow.frac + crushing_fine;
    blow.damage = int(total >> 8);
    blow.frac = int(total & 255);
    blow.crush_fine = crushing_fine;
}

static Blow player_record(const Fighter& attacker, const Target& struck, int clvl, Rng& rng, const Swing& swing, Rng* damage_rng, Rng* defender_rng) {
    std::optional<Fighter> shared;
    if (swing.missile) shared = missile_owner_share(attacker, swing);
    const Fighter& fighter = shared ? *shared : attacker;
    const bool moves_all = swing.function.func == int(MissileDamageFunction::kMoveAll) && swing.function.pct > 0 && swing.function.type >= 0;
    const Target target = bypassed(struck, moves_all ? 0 : fighter.bypass);   // FUN_005a91c0 clears the record's 0x700 flags
    Blow blow{ .hit_class = fighter.hit_class | swing.hit_class };
    blow.weapon = true;                          // a weapon record: hit flag 0x20 (FUN_0057b7d0; a missile's weapon share, 0x5ad893)
    blow.striker_events = fighter.hit_events;
    // A player struck (player_target): its defense with stat 33 / 32, a swing at it running unrolled (FUN_0057ec10).
    const bool player = target.unit_type == 0;
    Target aimed = target;
    if (player) aimed.armor_class += swing.missile ? target.def_missile : target.def_melee;
    const auto [attack_rating, defense] = player_to_hit(fighter, aimed, swing.ar_pct);
    const bool runner = player && target.running && !swing.missile;
    if (!swing.smite && !swing.sure_hit && !runner && rng(100) >= hit_chance(attack_rating, defense, clvl, target.level)) return blow;
    blow.prevent_heal = !swing.smite && !swing.sure_hit && fighter.prevent_heal;
    Rng& defence = defender_rng ? *defender_rng : rng;
    const int block = player && target.running ? target.block / 3 : target.block;   // FUN_00622d00: running, a third
    if (block > 0 && !moves_all && defence(100) < block) {
        blow.blocked = true;
        if (!swing.smite) return blow;      // FUN_005ce9f0 sets the hit bit again after the block check (0x5cebb0): Smite lands
    }
    if (player && !swing.smite) {           // FUN_0057dd60: Weapon Block standing, then dodge / avoid / evade
        if (!target.moving && target.weapon_block > 0 && defence(100) < target.weapon_block) { blow.blocked = true; return blow; }
        const int dodge = target.moving ? target.evade : swing.missile ? target.avoid : target.dodge;
        if (dodge > 0 && defence(100) < dodge) return blow;
    }
    blow.hit = true;
    if (swing.roll_only) return blow;
    std::int64_t low, high;                                  // 256ths
    int missile_pct = 0;                                     // a missile's hit %: on the roll, not on its ends
    if (swing.smite) {
        // FUN_0057b420 makes a minimum below 1 (in 256ths) one point (0x57b4d8) and, when the maximum is not above the minimum, the minimum plus
        // one point (0x57b4ea..0x57b4f4), both before the percents.
        std::int64_t base_low = (std::int64_t(fighter.smite_lo) << 8) + swing.skill_lo;
        if (base_low < 1) base_low = 256;
        std::int64_t base_high = (std::int64_t(fighter.smite_hi) << 8) + swing.skill_hi;
        if (base_high <= base_low) base_high = base_low + 256;
        std::tie(low, high) = melee_physical(base_low, base_high, std::int64_t(fighter.smite_pct) + swing.ed_pct, fighter.unit_min_pct, fighter.unit_max_pct);
    } else if (swing.kick) {
        const std::int64_t kick_pct = fighter.kick_pct + swing.ed_pct;
        // FUN_005d54b0 takes the percent of each part and adds it, so a percent below 0 is truncated toward zero
        // before the sum, not after (tools/emu/kick_damage.py).
        const auto raised = [](std::int64_t value, std::int64_t percent) { return value + value * percent / 100; };
        low = raised(swing.skill_lo, swing.ed_pct) + raised(std::int64_t(fighter.kick_lo) << 8, kick_pct);
        high = raised(swing.skill_hi, swing.ed_pct) + raised(std::int64_t(fighter.kick_hi) << 8, kick_pct);
    } else if (swing.missile) {
        // A missile's record (FUN_0064b860) and its hit (FUN_005a89a0): missile_physical, then the hit's % on the roll.
        const auto physical = missile_physical(fighter, target, swing);
        low = physical.low;
        high = physical.high;
        missile_pct = physical.hit_pct;
    } else {
        const std::int64_t percent = std::int64_t(fighter.phys_pct) + melee_record_pct(fighter, target, swing);
        std::tie(low, high) = melee_physical(fighter.phys_lo, fighter.phys_hi, percent, fighter.unit_min_pct, fighter.unit_max_pct);
    }
    Rng& physical_rng = damage_rng ? *damage_rng : rng;
    std::int64_t damage = swing.rolled ? *swing.rolled : high > low ? low + physical_rng(int(high - low)) : low;
    blow.rolled = damage;
    if (swing.missile) damage = missile_scaled(damage, missile_pct);
    // Vengeance's elements are its own base's share (FUN_005cfd20, drawn after the physical), not the physical's.
    const int vengeance = swing.vengeance ? vengeance_base(fighter.armed, fighter.stat_lo, fighter.stat_hi, physical_rng) : 0;
    // The mastery crit, critical strike and deadly strike are separate
    // rolls in that order; any one doubles (FUN_0057b7d0). Not kicks.
    const auto roll = [&](int chance) { return chance > 0 && rng(100) < chance; };
    const bool crit = swing.crit ? *swing.crit : roll(fighter.mastery_crit) || roll(fighter.critical) || roll(fighter.deadly);
    if (!swing.kick && !swing.smite && crit) { damage *= 2; blow.deadly = true; }
    if (!swing.missile) damage = damage * swing.srcdam / 128;   // a missile's record took its SrcDamage before the roll
    // A skill's own damage beside the weapon's SrcDam share (Blade Shield:
    // FUN_0056e170 then FUN_0057b7d0); kicks and Smite took theirs above.
    if (!swing.kick && !swing.smite && swing.skill_hi > 0)
        damage += swing.skill_hi > swing.skill_lo ? swing.skill_lo + rng(swing.skill_hi - swing.skill_lo) : swing.skill_lo;
    // Conversion, last in the build (FUN_0057b7d0, record +0x65 / +0x68):
    // pct % of the physical moves to the element, calc2's add comes after;
    // cold chills and poison runs at least 50 ticks, poison an eighth of
    // it a tick (record [10], 256ths).
    const std::int64_t conv = swing.conv_type >= 0 && swing.conv_type < 5 ? damage * std::clamp(swing.conv_pct, 0, 100) / 100 : 0;
    damage -= conv;
    // A missile's damage function 1 (FUN_005ad050) or 12 (FUN_005ad0f0): the moved part joins the row's element
    // below; 12 drops the rest of the physical too (FUN_005a91c0).
    const int moved = swing.missile && swing.function.type >= 0 ? moved_physical(int(damage), swing.function.pct) : 0;
    damage = moves_all ? 0 : damage - moved;
    // The physical stays in 256ths through the resistance (FUN_0057bf80 on the record's fine value) and
    // the life stat takes it as is (0057c852): the whole points go in `damage`, the part under a point in `frac`.
    const std::int64_t rolled_fine = target.paired(std::max<std::int64_t>(damage, 0) + std::int64_t(swing.flat) * 256);
    blow.phys = int(rolled_fine >> 8);
    if (player) blow.phys_raw_fine = int(rolled_fine);   // what a state's absorb takes from first (event 0xb, 0x57c2fc), the reduction after
    // A player's flat reduction (stat 34) comes off before its percent, a field left under 0 kept (FUN_0057bf80).
    const int signed_fine = player && target.dr_flat > 0 ? reduce_fine_signed(int(rolled_fine), target.res[0], target.dr_flat)
                                                          : resisted_fine(int(rolled_fine), target.res[0]);
    const int fine = std::max(signed_fine, 0);
    std::int64_t under = std::min(signed_fine, 0);              // the fields left under 0, summed into the total
    const int phys = fine >> 8;
    blow.frac = fine & 255;
    blow.phys_fine = signed_fine;
    // A player's magic damage reduction (stat 35) off fire, lightning, cold and magic before their resistance (FUN_0057bf80).
    const auto elem_res = [&](int whole, int res) {
        if (!player || target.mdr == 0) return resisted(whole, res);
        if (whole <= 0) return 0;
        whole -= target.mdr;
        if (whole > 0) return resisted(whole, res);
        under += std::int64_t(whole) << 8;
        return 0;
    };
    // A player's field (256ths, after the pair) through FUN_0057c1e0 once: MDR, the resistance, then its gear's absorb
    // (FUN_0057bf10); a field left under 0 is summed into the total. The field, what it came to and what the absorb took
    // stay in the blow (elem_raw_fine, elem_fine, elem_took) for the struck player's frame.
    const auto player_field_fine = [&](std::size_t element, int field, int res) {
        const int abs_pct = target.absorb_pct[element], abs_flat = target.absorb_flat[element];
        const int field_fine = elemental_fine(field, target.mdr << 8, res, true, abs_pct, abs_flat);
        blow.elem_raw_fine[element] = field;
        blow.elem_fine[element] = field_fine;
        blow.elem_took[element] = elemental_took(field, target.mdr << 8, res, true, abs_pct, abs_flat);
        if (field_fine > 0) return field_fine;
        under += field_fine;
        return 0;
    };
    // The stun: the skill's, else the gear's stat 66 x the share (FUN_0057b7d0: [0x11] when 0).
    const int stun = swing.stun_ticks > 0 ? swing.stun_ticks : fighter.stun_len * swing.srcdam / 128;
    if (swing.smite) {
        blow.slow = fighter.item_slow;   // a Smite is a melee record too: event 5 carries item_slow's func 19
        blow.item_freeze = fighter.item_freeze; blow.item_howl = fighter.item_howl;
        blow.damage = phys;
        blow.knockback = swing.knockback;
        blow.stun_ticks = std::min(stun, 250);
        return blow;
    }
    static constexpr int kRes[5] = { 2, 3, 4, 5, 1 };             // element -> Target::res index
    // On a player the share and the gear's roll are one field: FUN_0057b420 writes the share in the record's fire /
    // lightning / cold (+0x10 / +0x1c / +0x24), FUN_0057b7d0 adds the gear's roll to it (FUN_0057a8e0 takes the field,
    // 0x57b940..0x57b9b5) and the conversion last (its switch on +0x65: fire +0x10, lightning +0x1c, magic +0x20, cold
    // +0x24), and FUN_0057c1e0 pairs and reduces each field once (MDR, the resistance, the absorb).
    const bool one_field = player && !swing.missile;
    int elem = conv > 0 && swing.conv_type != 3 && !one_field ? elem_res(int(target.paired(conv) >> 8), target.res[std::size_t(kRes[swing.conv_type])]) : 0;
    int marking = swing.conv_type != 4 ? elem : 0;                 // what FUN_0057ce30 sees: the record's fire / lightning / cold / poison, not magic (+0x20)
    const std::array<int, 3> share_fine = { mul_div(vengeance, swing.fire_pct, 100), mul_div(vengeance, swing.ltng_pct, 100), mul_div(vengeance, swing.cold_pct, 100) };
    std::array<std::int64_t, 5> player_field{};                    // fire, lightning, cold, -, magic before the pair, 256ths
    if (one_field) {
        for (std::size_t element = 0; element < share_fine.size(); ++element) player_field[element] = share_fine[element];
    } else {
        for (std::size_t element = 0; element < share_fine.size(); ++element) {
            if (share_fine[element] <= 0) continue;
            const int share_field = int(target.paired(share_fine[element])), share_res = target.res[std::size_t(kRes[element])];
            const int dealt = player ? player_field_fine(element, share_field, share_res) : resisted_fine(share_field, share_res);
            elem += dealt >> 8;
            blow.frac += dealt & 255;
            marking += dealt;                                    // a share under a point marks too (FUN_0057ce30 sees the field)
        }
    }
    // A missile's elements are its record's (missile_record), each rolled once in 256ths on the missile's
    // seed (FUN_005a8910: none unless both ends are over 0, low + rand(the gap)), the resistance less the
    // pierce (FUN_0057be00, at least -100) on the fine value: the part under a point goes in `frac`.
    if (swing.missile) {
        const auto record = missile_record(swing.element, attacker, missile_srcdam(attacker, swing));
        const auto draw = [&](std::size_t element, int* shared_roll) {
            const int end_low = std::min(record.fine[element].first, record.fine[element].second);
            const int end_high = std::max(record.fine[element].first, record.fine[element].second);
            if (end_low <= 0) return 0;
            const int element_roll = shared_roll && *shared_roll >= 0 ? *shared_roll : end_low + physical_rng(end_high - end_low);
            if (shared_roll) *shared_roll = element_roll;
            return element_roll;
        };
        std::array<int, 5> rolls{};
        for (std::size_t element = 0; element < rolls.size(); ++element) rolls[element] = draw(element, swing.shared ? &swing.shared->record[element] : nullptr);
        // 12 rolls its element again (FUN_005a8c70) and clears every other field, and the cold lengths of a row not cold; 1 keeps them.
        if (moves_all) {
            const int again = draw(std::size_t(swing.function.type), nullptr);
            rolls.fill(0);
            rolls[std::size_t(swing.function.type)] = again;
        }
        if (moved > 0) rolls[std::size_t(swing.function.type)] += moved;
        const auto cold = moves_all && swing.function.type != 2 ? ColdLengths{} : missile_cold_lengths(swing.function.func, swing.function.par1, record.cold_len);
        blow.freeze_ticks = cold.freeze;
        for (std::size_t element = 0; element < rolls.size(); ++element) {
            const int end_high = std::max(record.fine[element].first, record.fine[element].second);
            int res = target.res[std::size_t(kRes[element])];
            if (element < 4 && res < 100) res -= swing.pierce[element];
            res = std::max(res, -100);
            // The cold's length chills with a cold field there, a roll of it or not (missile_blow's, a 0 low end too).
            if (element == 2 && end_high > 0) blow.chill_ticks = std::max(blow.chill_ticks, resisted(cold_protected(cold.chill, target), res));
            if (rolls[element] <= 0) continue;
            const int element_fine = int(target.paired(rolls[element]));
            if (element == 3) {
                // The hit's length (FUN_005a89a0, 0x5a8a7d..): the missile's stat 0x3b over its 0x146 when that is
                // over 1 (FUN_0064ac60 put +0x3c / +0x40 there), toward zero. tools/emu/missile_poison_len.py.
                const int length = swing.hit_poison_len > 0 ? swing.hit_poison_len
                                 : record.poison_count > 1 ? record.poison_len / record.poison_count : record.poison_len;
                const int ticks = std::max(length, 1);
                blow.poison += resisted(int(std::int64_t(element_fine) * ticks >> 8), res);
                blow.poison_ticks = std::max(blow.poison_ticks, ticks);
                if (resisted_fine(element_fine, res) > 0) ++marking;   // the record's poison field (a frame, 256ths) marks as the others
                continue;
            }
            const int resisted_element = player ? player_field_fine(element, element_fine, res) : resisted_fine(element_fine, res);
            elem += resisted_element >> 8;
            blow.frac += resisted_element & 255;
            if (element != 4 && resisted_element > 0) ++marking;
        }
    }
    int gear_cold = 0;                                             // the gear's cold roll (whole points)
    for (int element = 0; element < 5 && !swing.missile; ++element) {
        const auto [elo, ehi] = fighter.elem[std::size_t(element)];
        if (ehi <= 0) continue;
        // The gear's cold puts its length in the record with any cold rolled
        // (FUN_0057b7d0: +0x30 when +0x24 > 0, before resistance), and
        // FUN_0057c6c0 chills on it untested: cold resisted under a point
        // still chills; so does a conversion to cold, at least 50 frames (case 4).
        const int element_roll = physical_rng.range(elo, ehi);
        if (element == 2) gear_cold = element_roll;
        if (element == 2 && element_roll > 0) blow.chill_ticks = std::max(blow.chill_ticks, resisted(fighter.cold_len, target.res[4]));   // the length less cold resist too (FUN_0057c1e0)
        // On a player each field stays in 256ths through the pair's 17 % and the reduction (FUN_0057c1e0), the part under a point in `frac`.
        if (one_field && element != 3) {
            player_field[std::size_t(element)] += std::int64_t(element_roll) << 8;
            continue;
        }
        const int element_damage = resisted(int(target.paired(element_roll)), target.res[std::size_t(kRes[element])]);
        if (element == 3) { blow.poison = element_damage; blow.poison_ticks = std::max(fighter.poison_len, 1); continue; }
        elem += element_damage;
        if (element != 4) marking += element_damage;
    }
    // Vengeance's chill (vengeance_chill_length): FUN_0057c6c0 calls FUN_0057af80 with +0x30 (0x57c8a8) whatever the cold
    // field came to, and it chills on a length over 0 alone. A cold share resisted to nothing (or a player's MDR over
    // it) chills all the same.
    if (swing.vengeance) {
        const int cold_fine = share_fine[2] + (gear_cold > 0 ? gear_cold << 8 : 0);
        if (const int length = vengeance_chill_length(swing.cold_len, cold_fine, fighter.cold_len, swing.srcdam); length > 0)
            blow.chill_ticks = std::max(blow.chill_ticks, resisted(length, target.res[4]));
    }
    if (one_field && conv > 0 && swing.conv_type != 3) player_field[std::size_t(swing.conv_type)] += conv;
    for (std::size_t element = 0; element < player_field.size() && one_field; ++element) {
        if (player_field[element] <= 0) continue;
        const int dealt = player_field_fine(element, int(target.paired(player_field[element])), target.res[std::size_t(kRes[element])]);
        elem += dealt >> 8;
        blow.frac += dealt & 255;
        if (element != 4) marking += dealt;
    }
    if (conv > 0 && swing.conv_type == 3) {
        const int ticks = std::max(fighter.poison_len, 50);
        blow.poison += resisted(int(target.paired(conv / 8) * ticks >> 8), target.res[5]);
        blow.poison_ticks = std::max(blow.poison_ticks, ticks);
    }
    if (conv > 0 && swing.conv_type == 2)
        blow.chill_ticks = std::max(blow.chill_ticks, resisted(std::max(fighter.elem[2].second > 0 ? fighter.cold_len : 0, 50), target.res[4]));
    blow.slow = fighter.item_slow;   // its gear's domeleedamage / domissiledamage (event 5 / 6) carry item_slow's func 19
    blow.item_freeze = fighter.item_freeze; blow.item_howl = fighter.item_howl;
    blow.missile = swing.missile;
    blow.knockback = fighter.knockback || swing.knockback;
    blow.stun_ticks = std::min(stun, 250);
    // The record's total (the fields, a player's under 0 summed in) is clamped once (0057c852); the crush is no part of it
    // (FUN_005bffc0 takes the life itself), so strike_hooks adds it after the clamp.
    std::int64_t total = (std::int64_t(phys + elem) << 8) + blow.frac + under;
    if (player) blow.sum = int(total);
    total = std::max<std::int64_t>(total, 0);
    blow.damage = int(total >> 8);
    blow.frac = int(total & 255);
    blow.elemental = marking > 0 || blow.poison > 0;
    if (!swing.stored) strike_hooks(blow, fighter, struck, clvl, rng);
    return blow;
}

// A pet's or a hireling's swing may be its MonStats' critical hit: the record's draws again, each field doubled where
// the pair's percent is taken (a missile's is its caller's, Fight::missile_hit_blow). Its roll is the record's (FUN_0057b7d0 ->
// FUN_005a5560), so the strike hooks (FUN_0057c6c0) draw after it.
Blow player_blow(const Fighter& attacker, const Target& struck, int clvl, Rng& rng, const Swing& swing, Rng* damage_rng, Rng* defender_rng) {
    if (swing.missile || attacker.monster_crit <= 0) return player_record(attacker, struck, clvl, rng, swing, damage_rng, defender_rng);
    const Rng rng_before = rng, defender_before = defender_rng ? *defender_rng : Rng{}, damage_before = damage_rng ? *damage_rng : Rng{};
    Swing recorded = swing;
    recorded.stored = true;
    auto plain = player_record(attacker, struck, clvl, rng, recorded, damage_rng, defender_rng);
    if (!plain.hit || !monster_crit(attacker.monster_crit, rng)) {
        if (!swing.stored) strike_hooks(plain, attacker, struck, clvl, rng);
        return plain;
    }
    const Rng rng_after = rng, defender_after = defender_rng ? *defender_rng : Rng{}, damage_after = damage_rng ? *damage_rng : Rng{};
    rng = rng_before;
    if (defender_rng) *defender_rng = defender_before;
    if (damage_rng) *damage_rng = damage_before;
    Target twice = struck;
    twice.pair_pct *= 2;
    auto doubled = player_record(attacker, twice, clvl, rng, recorded, damage_rng, defender_rng);
    doubled.monster_crit = true;
    rng = rng_after;
    if (defender_rng) *defender_rng = defender_after;
    if (damage_rng) *damage_rng = damage_after;
    if (!swing.stored) strike_hooks(doubled, attacker, twice, clvl, rng);
    return doubled;
}

// A monster's attack on the player (`motion`: its mode, standing, WL or RN;
// `missile`: a spike rather than a swing): hit chance against defense plus
// the vs-melee / vs-missile bonus, but a swing at a running player always
// lands (FUN_0057ec10: mode 3 skips FUN_0057d9b0); then the defender's rolls
// (FUN_0057dfb0 / FUN_0057dd60): block (a third while running, FUN_00622d00
// and mode not 2: walking keeps it whole), Weapon Block standing (two claws:
// weapon class HT2), then evade
// while moving, else dodge a swing / avoid a missile (`sure`: none of
// these, the record's hit bit set without FUN_0057ec10: DiabRun's
// ResultFlags 1, DiabCold's, a monster's Charge); then physical damage
// less damage-reduced % then flat (it can reach 0), and each elemental
// attack (at its chance) less resistance, fire / lightning / cold less
// magic damage reduction.

// Cold chills for El Dur ticks (stat 56, added in FUN_0057b7d0), see
// chill_length. Poison (stats 57/58 = El min/max x 10, 59 = Dur x 2,
// LAB_005a502b) is life per tick in 256ths less poison resist, for its
// ticks less poison length reduction (the resist table at 0x732980 via
// FUN_0057bf80: value x (100 - res) / 100). Chill on the player:
// FUN_0057c140 zeroes cold and freeze length for cannot be frozen (stat
// 153), else halves them for half freeze duration (118); the cold resist
// cuts them (FUN_0057c1e0). A player's freeze is chill (FUN_0057b230 ->
// FUN_0057af80: state 11, -50 velocitypercent, attackrate and
// other_animrate, at least 1 tick, only ever lengthened).
int chill_length(const Fighter& defender, int len) {
    if (defender.cannot_freeze) return 0;
    return resisted(defender.half_freeze ? len / 2 : len, defender.res[2]);
}

Defended defender_rolls(const Fighter& defender, Motion motion, bool missile, bool can_block, Rng& defence) {
    const bool moving = motion != Motion::standing, running = motion == Motion::running;
    if (can_block && defender.block > 0 && defence(100) < (running ? defender.block / 3 : defender.block)) return { .blocked = true };
    if (!moving && defender.weapon_block > 0 && defence(100) < defender.weapon_block) return { .blocked = true };
    const int dodge = moving ? defender.evade : missile ? defender.avoid : defender.dodge;
    if (dodge > 0 && defence(100) < dodge) return { .dodged = true };
    return {};
}

bool monster_crit(int chance, Rng& attacker_seed) { return chance > 0 && int(attacker_seed(100)) < chance; }

// `record_scale`: 2 when its critical hit landed.
static Taken monster_record(const Fighter& defender, int dlvl, Motion motion, const MonStats& attacker, bool second_attack, Rng& rng,
                            bool missile, bool sure, bool exact, Rng* defender_rng, Rng* damage_rng, int record_scale) {
    Taken taken;
    const bool running = motion == Motion::running;
    Rng& defence = defender_rng ? *defender_rng : rng;
    Rng& rolled = damage_rng ? *damage_rng : rng;         // a missile's damage: its own seed (FUN_005a89a0)
    if (!sure) {
        if (!(running && !missile) && !attacker.no_hit_roll && rng(100) >= hit_chance(attacker.to_hit, defender.defense + (missile ? defender.def_missile : defender.def_melee), attacker.level, dlvl))
            return taken;
        if (const auto defended = defender_rolls(defender, motion, missile, !(missile && attacker.unblockable), defence); defended.any()) {
            taken.blocked = defended.blocked;
            taken.dodged = defended.dodged;
            return taken;
        }
    }
    taken.hit = true;
    // FUN_0057b420: min << 8 + rand((max - min) << 8) on the attacker's seed, the top never rolled; FUN_0057c1e0
    // reduces that record in 256ths (reduce_fine) and the life stat takes it as is (0057c852). A missile's
    // FUN_005a89a0 draws on the missile's own seed with no clamp; here it shares the roll (unverified).
    // `exact`: a record the caller builds itself (Corpse Explosion FUN_005c4d10, Diablo's cold touch FUN_005cce80: min == max
    // straight into FUN_0057c6c0 with the reduce flag, V read 005c4dc1 / 005ccf3f): not FUN_0057b420's roll, so no 256ths
    // are added, no clamp and no draw; the reduction and the absorbs still apply (57c6c0 calls 57c1e0 at 57c7a0).
    int low = second_attack ? attacker.a2_min : attacker.a1_min, high = second_attack ? attacker.a2_max : attacker.a1_max;
    if (!missile && !exact) { low = std::max(low, 1); high = std::max(high, low + 1); }   // min at least 1, max at least min + 1: an empty range still draws
    taken.raw = exact ? low * 256 : low * 256 + rolled((high - low) * 256);
    // A shot's damage function 1 on the rolled record (FUN_005adf10 runs it after FUN_005a89a0, before FUN_0057c1e0).
    std::array<int, 5> moved_fine{};
    if (missile && attacker.move_pct > 0 && attacker.move_type >= 0 && attacker.move_type < 5 && attacker.move_type != 3) {
        const int moved = moved_physical(taken.raw, attacker.move_pct);
        taken.raw -= moved;
        moved_fine[std::size_t(attacker.move_type)] = moved;
    }
    // FUN_0057c060 (0x57c060), the attacker / defender pair's percent: a prime
    // evil (MonStats +0xc & 0x80) on a player's pet (unit +0xc4 bit 31), 200
    // a hireling, else 400. FUN_0057c1e0 takes each damage field above 0 to
    // v x pct / 100 (FUN_00483360) before the absorbs and reductions. Its
    // other pairs (a player or a hireling or pet on a player 17, hireling on
    // hireling 25) don't come up here. The table's +0x20 flag is set on the
    // poison damage row (8, +0x28) but not the poison length's (7, +0x2c).
    // A hireling on a MonStats boss takes the difficulty's DifficultyLevels
    // row +0x38, HireableBossDamagePercent (the context's +4: FUN_00611d30,
    // 0x57c206); here the attacker is always a monster, never a hireling:
    // the merc's own blows take it through Target::pair_pct (Fight::merc_target).
    const int pair_pct = attacker.prime_evil ? defender.prime_evil_pct : 100;
    const auto pair_scaled = [&](int fine) { return pair_pct != 100 && fine > 0 ? int(std::int64_t(fine) * pair_pct / 100) : fine; };
    taken.raw = pair_scaled(taken.raw * record_scale);
    // FUN_0057bf80, per field of the record: the flat reduction (physical: stat 34 then the percent; the elements and magic: the magic damage
    // reduction) comes off FIRST, then the resistance on what is still above 0; a field left under 0 is stored and summed into the record total
    // (+0x4c), which is clamped once (0057c852). A type's rows are one field of the record.
    const int physical_fine = reduce_fine_signed(taken.raw, defender.dr_pct, defender.dr_flat);
    taken.physical = std::max(physical_fine, 0) >> 8;
    taken.physical_fine = physical_fine;
    std::int64_t total = physical_fine;
    for (const auto& element : attacker.elements) {
        if (element.type < 0 || element.type >= kElLifeDrain || element.mode != (second_attack ? "A2" : "A1") || (element.pct < 100 && rng(100) >= element.pct)) continue;
        const int roll = rolled.range(element.min, element.max);
        switch (element.type) {
            case 2: if (roll > 0) taken.chill_ticks = std::max(taken.chill_ticks, chill_length(defender, element.dur)); [[fallthrough]];
            case 0: case 1: case 4: if (roll > 0) taken.element_raw[std::size_t(element.type)] += roll; break;
            case 3: if (const int per = resisted(pair_scaled(roll * 10 * record_scale), defender.res[3]); per >= taken.poison) { taken.poison = per; taken.poison_ticks = resisted(element.dur * 2, defender.plr); } break;
            default: break;
        }
    }
    // The drains (FUN_0057b7d0: FUN_0057a8e0 over stats 0x3c / 0x3e / 0x40 and the next, from `min << 8` up to, not
    // including, `max << 8`; a missile's record, FUN_005a89a0, takes the min stat as it is) and the stun's length (stat 0x42,
    // while the record has none). Rows 9..11 of the table at 0x732980 have no resistance and no reduction, only the pair's
    // percent; FUN_0057c1e0 sums the life drain into a monster's record total (+0x4c), not the mana or stamina.
    // A stat's min and max (FUN_005a4f50 puts the swing's El on them; Mana Burn keeps its own on the mana pair, stored
    // x << 8), then one roll a stat, life, mana, stamina (FUN_0057b7d0).
    std::array<std::pair<int, int>, 3> drains{};
    if (!missile) drains[1] = { attacker.mana_burn_min << 8, attacker.mana_burn_max << 8 };
    for (const auto& element : attacker.elements) {
        if (element.type < kElLifeDrain || element.mode != (second_attack ? "A2" : "A1") || (element.pct < 100 && rng(100) >= element.pct)) continue;
        if (element.type == kElStun) { if (taken.stun_ticks == 0) taken.stun_ticks = element.dur; continue; }
        if (element.max <= 0) continue;
        auto& [least, most] = drains[std::size_t(element.type - kElLifeDrain)];
        least += element.min; most += element.max;
    }
    for (std::size_t stat = 0; stat < drains.size(); ++stat) {
        const auto [least, most] = drains[stat];
        if (most <= 0) continue;
        const int stat_low = least << 8, stat_high = most << 8;
        const int fine = pair_scaled(missile ? least : stat_high > stat_low ? stat_low + rolled(stat_high - stat_low) : stat_low);
        (stat == 0 ? taken.life_drain_fine : stat == 1 ? taken.mana_drain_fine : taken.stamina_drain_fine) += fine;
    }
    total += taken.life_drain_fine;
    for (std::size_t type = 0; type < attacker.enchants.size(); ++type)      // a boss's enchants and its gear's elements, after its elements
        if (const auto& enchant = attacker.enchants[type]; enchant && type != 3) {
            const int roll = rolled.range(enchant->first, enchant->second);
            if (roll <= 0) continue;
            if (type == 2) taken.chill_ticks = std::max(taken.chill_ticks, chill_length(defender, attacker.enchant_len));
            taken.element_raw[type] += roll;
        }
    for (const int type : { 0, 1, 2, 4 }) {
        taken.element_raw[std::size_t(type)] *= record_scale;
        if (pair_pct != 100) taken.element_raw[std::size_t(type)] = pair_scaled(taken.element_raw[std::size_t(type)] * 256) >> 8;   // 200 / 400: whole points stay whole
        const int roll = taken.element_raw[std::size_t(type)];
        const int moved = pair_scaled(moved_fine[std::size_t(type)] * record_scale);
        if (roll <= 0 && moved <= 0) continue;
        const int field = std::max(roll, 0) * 256 + moved;
        taken.element_moved[std::size_t(type)] = moved;
        const int fine = elemental_fine(field, defender.mdr * 256, type != 4 ? defender.res[std::size_t(type)] : defender.res_magic, true,
                                        defender.absorb_pct[std::size_t(type)], defender.absorb_flat[std::size_t(type)]);
        taken.element_fine[std::size_t(type)] = fine;
        taken.element_took[std::size_t(type)] = elemental_took(field, defender.mdr * 256, type != 4 ? defender.res[std::size_t(type)] : defender.res_magic, true,
                                                               defender.absorb_pct[std::size_t(type)], defender.absorb_flat[std::size_t(type)]);
        taken.element_dealt[std::size_t(type)] = std::max(fine, 0) >> 8;
        if (type != 4) taken.elemental += taken.element_dealt[std::size_t(type)];
        total += fine;
    }
    taken.sum = int(total);
    total = std::max(total, std::int64_t(0));
    taken.damage = int(total >> 8);
    taken.frac = int(total & 255);
    if (attacker.poison_max > 0)
        if (const int per = resisted(pair_scaled(rolled.range(attacker.poison_min, attacker.poison_max) * record_scale), defender.res[3]); per >= taken.poison) {
            taken.poison = per; taken.poison_ticks = resisted(attacker.poison_len, defender.plr);
        }
    return taken;
}

// The critical hit's draw comes after every other of the record's, so it's built again from the same seeds when it
// lands. A missile's record gets the draw though the unit blocked or dodged it (FUN_005ad730 at 0x5ad884).
Taken monster_blow(const Fighter& defender, int dlvl, Motion motion, const MonStats& attacker, bool second_attack, Rng& rng,
                   bool missile, bool sure, bool exact, Rng* defender_rng, Rng* damage_rng) {
    if (exact || attacker.crit <= 0) return monster_record(defender, dlvl, motion, attacker, second_attack, rng, missile, sure, exact, defender_rng, damage_rng, 1);
    const Rng rng_before = rng, defender_before = defender_rng ? *defender_rng : Rng{}, damage_before = damage_rng ? *damage_rng : Rng{};
    const auto plain = monster_record(defender, dlvl, motion, attacker, second_attack, rng, missile, sure, exact, defender_rng, damage_rng, 1);
    if (!plain.hit && !(missile && (plain.blocked || plain.dodged))) return plain;
    if (!monster_crit(attacker.crit, rng) || !plain.hit) return plain;
    const Rng rng_after = rng, defender_after = defender_rng ? *defender_rng : Rng{}, damage_after = damage_rng ? *damage_rng : Rng{};
    rng = rng_before;
    if (defender_rng) *defender_rng = defender_before;
    if (damage_rng) *damage_rng = damage_before;
    auto doubled = monster_record(defender, dlvl, motion, attacker, second_attack, rng, missile, sure, exact, defender_rng, damage_rng, 2);
    doubled.monster_crit = true;
    rng = rng_after;
    if (defender_rng) *defender_rng = defender_after;
    if (damage_rng) *damage_rng = damage_after;
    return doubled;
}

Taken blast_damage(const Fighter& defender, int phys_fine, int elem_type, int elem_fine, int chill_frames, bool prime_evil) {
    Taken taken;
    taken.hit = true;
    taken.struck_event = false;            // an area's record (FUN_0057e090 -> FUN_005ad730): its blast missile's share wasn't traced
    const int pair_pct = prime_evil ? defender.prime_evil_pct : 100;
    const auto pair_scaled = [&](int fine) { return pair_pct != 100 && fine > 0 ? mul_div(fine, pair_pct, 100) : fine; };
    taken.raw = pair_scaled(phys_fine);
    const int physical_fine = reduce_fine_signed(taken.raw, defender.dr_pct, defender.dr_flat);
    taken.physical = std::max(physical_fine, 0) >> 8;
    taken.physical_fine = physical_fine;
    std::int64_t total = physical_fine;
    if (elem_type >= 0 && elem_type < 5 && elem_type != 3 && elem_fine > 0) {
        const auto slot = std::size_t(elem_type);
        const int raw_elem = pair_scaled(elem_fine);
        const int res = elem_type != 4 ? defender.res[slot] : defender.res_magic;
        const int fine = elemental_fine(raw_elem, defender.mdr * 256, res, true, defender.absorb_pct[slot], defender.absorb_flat[slot]);
        const int took = elemental_took(raw_elem, defender.mdr * 256, res, true, defender.absorb_pct[slot], defender.absorb_flat[slot]);
        taken.element_raw[slot] = raw_elem >> 8;
        taken.element_fine[slot] = fine;
        taken.element_took[slot] = took;
        taken.element_dealt[slot] = std::max(fine, 0) >> 8;
        if (elem_type != 4) taken.elemental += taken.element_dealt[slot];
        total += fine;
    }
    if (elem_type == 2 && chill_frames > 0) taken.chill_ticks = chill_length(defender, chill_frames);
    taken.sum = int(total);
    total = std::max(total, std::int64_t(0));
    taken.damage = int(total >> 8);
    taken.frac = int(total & 255);
    return taken;
}

// A kill's experience by the level difference (FUN_0057e2f0), in 256ths:
// the character above the monster by 6..10+ 207 / 159 / 110 / 61 / 13
// (0x6e1668); the monster above by 6..10+ 225 / 174 / 92 / 38 / 5
// (0x6e1694), or clvl / mlvl once the character's level is 25 or more.
std::int64_t kill_exp(int exp, int clvl, int mlvl) {
    static constexpr std::array<int, 11> kCharacterAbove{ 256, 256, 256, 256, 256, 256, 207, 159, 110, 61, 13 };
    static constexpr std::array<int, 11> kMonsterAbove{ 256, 256, 256, 256, 256, 256, 225, 174, 92, 38, 5 };
    int factor = 0;
    if (mlvl <= clvl) factor = kCharacterAbove[std::size_t(std::min(clvl - mlvl, 10))];
    else if (clvl >= 25 && mlvl > 0) return scale(exp, clvl, mlvl);
    else factor = kMonsterAbove[std::size_t(std::min(mlvl - clvl, 10))];
    return factor == 256 ? exp : scale(exp, factor, 256);
}

// A kill award's ExpRatio step (FUN_0057e390): `award` unapplied outside
// `shift` 1..31 or at 0 or less; otherwise (award >> shift) x ratio when
// award x ratio would overflow INT32_MAX, else award x ratio >> shift.

// Oracled bit-for-bit (game.exe's own ratio and shift, from Experience.txt
// through TXT_Experience_GetExpRatio, FUN_00613e60):
// tools/emu/xp_ratio.py.
std::int64_t exp_ratio_apply(std::int64_t award, int ratio, int shift) {
    if (award <= 0 || shift < 1 || shift > 31) return award;
    return award > (0x7fffffff >> (((ratio >> shift) + shift) & 31)) ? (award >> shift) * ratio : award * ratio >> shift;
}

// What a kill gives a unit of level `clvl` (FUN_0057e480): 1 for a kill
// worth none, 0 at `max_level` (Experience.txt MaxLvl); else kill_exp, then
// the level's ExpRatio (`ratios`, by level) through exp_ratio_apply, then
// + item_addexperience % of that.
std::int64_t kill_award(int exp, int clvl, int mlvl, int add_pct, std::span<const int> ratios, int shift, int max_level) {
    if (exp < 1) return 1;
    if (clvl >= max_level) return 0;
    auto award = int(exp_ratio_apply(kill_exp(exp, clvl, mlvl), clvl >= 1 && std::size_t(clvl) < ratios.size() ? ratios[std::size_t(clvl)] : 0, shift));
    if (add_pct != 0) award += scale(award, add_pct, 100);
    return award;
}

// A kill's experience shared by the party members who share it
// (FUN_0057e6c0), by their character levels: two or more make the total
// the kill's + (n - 1) x exp x 89 / 256 (32-bit, rounded toward zero), and
// each member's share is its level x (total / the levels' sum), the
// quotient a float (x87 FSTP) and the product truncated (_ftol). Each share
// then takes its member's level penalty (kill_exp). One member (or none):
// the kill's, unshared.

// The quotient (0x57e754: FILD, FIDIV, FSTP float) comes out the same
// through a double: an int over a level sum under 2^28 is never within
// 2^-53 of a float's halfway point without being on it, so rounding to 53
// bits first (or 64, or the 24 of a single-precision FPU) can't move it.
std::vector<std::int64_t> party_shares(int exp, std::span<const int> levels) {
    if (levels.size() < 2) return std::vector<std::int64_t>(levels.size(), exp);
    const auto grown = std::int32_t(std::uint32_t(levels.size() - 1) * std::uint32_t(exp) * 0x59u);
    const std::int32_t total = grown / 256 + exp;
    std::int64_t sum = 0;
    for (const int level : levels) sum += level;
    const float share = sum > 0 ? float(double(total) / double(sum)) : 0.f;
    std::vector<std::int64_t> out;
    for (const int level : levels) out.push_back(std::int64_t(double(level) * double(share)));
    return out;
}

// FUN_0057e510 (SUnitDmg.cpp; ESI the player, the stack the game, the level before and the award): stat 13 + the
// award in 32 bits (0x57e533, so a sum past 2^32 wraps), lowered to FUN_00611800(class, FUN_00611830(class) - 1)
// when above it unsigned (0x57e545 JBE); stat 29 takes the gain (the capped sum less the old), stat 13 the sum; a
// level other than the one before (FUN_00611860) runs the level-up (FUN_00570880, FUN_005c0c30 event 0xc). Every
// class's MaxLvl is 99 and its row 98 3520485254 in 1.14d's Experience.txt. tools/emu/exp_add.py.
std::uint32_t exp_after_award(std::uint32_t exp, std::int32_t award, std::uint32_t cap) {
    return std::min(exp + std::uint32_t(award), cap);
}

// FUN_00611800 (class, level): the bin's row level + 1, the class's column (a class past 0..6 reads 0's; every
// column is the Amazon's in 1.14d). It checks no level; d2d answers -1 past the table.
std::int64_t exp_of_level(const std::vector<std::int64_t>& exp_next, int level) {
    return level >= 0 && std::size_t(level) < exp_next.size() ? exp_next[std::size_t(level)] : -1;
}

// FUN_00611860 (class, exp): from the row of level 0, a level for each threshold at or under `exp` (unsigned),
// stopping at the class's MaxLvl (the bin's row 0).
int level_of_exp(const std::vector<std::int64_t>& exp_next, int max_level, std::uint32_t exp) {
    int level = 0;
    while (std::size_t(level) < exp_next.size() && exp >= std::uint32_t(exp_next[std::size_t(level)]) && level < max_level) ++level;
    return level;
}

void fill_exp_gaps(std::vector<std::int64_t>& exp_next) {
    const auto last = std::ranges::find_if(exp_next.rbegin(), exp_next.rend(), [](std::int64_t value) { return value != -1; });
    const auto present = std::size_t(exp_next.rend() - last);
    for (std::size_t level = 0; level < present; ++level)
        if (exp_next[level] == -1) exp_next[level] = level == 0 ? 0 : exp_next[level - 1];
}

namespace {

// FUN_00570880's gains: each level from the stat's to the one the experience reaches, its points and maxima, then full.
int level_up(d2d::d2s::Stats& stats, const std::vector<std::int64_t>& exp_next, const ClassGains& gains, int max_level) {
    using namespace d2d::d2s;
    int gained = 0;
    for (;;) {
        const auto lvl = stats.get(kLevel);
        if (lvl < 1 || lvl >= level_of_exp(exp_next, max_level, std::uint32_t(stats.values[kExp]))) break;
        ++stats.values[kLevel];
        ++gained;
        stats.values[kStatPts] += gains.stat_per_level;
        stats.values[kSkillPts] += 1;
        for (const auto& [cur, max, per_level] : { std::tuple{ kLife, kMaxLife, gains.life_per_level },
                                    std::tuple{ kStamina, kMaxStamina, gains.stamina_per_level },
                                    std::tuple{ kMana, kMaxMana, gains.mana_per_level } }) {
            stats.values[std::size_t(max)] += std::int64_t(per_level) * 64;
            stats.values[std::size_t(cur)] += std::int64_t(per_level) * 64;
        }
    }
    // Then full (FUN_00570880: FUN_00625d10 / 25d60 / 25db0): life only if
    // it's above 0, mana and stamina always.
    if (gained) {
        if (stats.values[kLife] > 0) stats.values[kLife] = stats.values[kMaxLife];
        stats.values[kMana] = stats.values[kMaxMana];
        stats.values[kStamina] = stats.values[kMaxStamina];
    }
    return gained;
}

}  // namespace

// Adds an award and its lastexp stat, then applies FUN_0057e510's level-up effects.
int gain_exp(d2d::d2s::Stats& stats, std::int64_t exp, const std::vector<std::int64_t>& exp_next, const ClassGains& gains, int max_level) {
    using namespace d2d::d2s;
    const auto cap_row = std::size_t(std::max(max_level - 1, 0));
    const std::uint32_t cap = cap_row < exp_next.size() && exp_next[cap_row] > 0 ? std::uint32_t(exp_next[cap_row]) : 0xffffffffu;
    const std::uint32_t old_exp = std::uint32_t(stats.values[kExp]);
    const std::uint32_t new_exp = exp_after_award(old_exp, std::int32_t(exp), cap);
    stats.values[kLastExperience] = std::int32_t(new_exp - old_exp);
    stats.values[kExp] = new_exp;
    return level_up(stats, exp_next, gains, max_level);
}

// FUN_0058c5c0: the award cut to the next level's span (FUN_00611800 of level + 1 less level's, a signed compare);
// then while some is left and the level is under MaxLvl, each step to what ends the level (stat 30, FUN_00611800 of
// the level as every level-up leaves it, 0x5708dd) sets stat 13 to it and lastexp to the step's need and levels up
// (FUN_00570880); a smaller rest is added. No lastexp without a level-up, no MaxLvl - 1 cap, no event 0xc.
int rite_award(d2d::d2s::Stats& stats, std::int64_t award, const std::vector<std::int64_t>& exp_next, const ClassGains& gains, int max_level) {
    using namespace d2d::d2s;
    int level = int(stats.get(kLevel));
    if (level >= max_level) return 0;
    const auto row = [&](int which) { return std::uint32_t(exp_of_level(exp_next, which)); };
    std::uint32_t rest = std::uint32_t(std::min(std::int32_t(award), std::int32_t(row(level + 1) - row(level))));
    int gained = 0;
    while (rest != 0 && level < max_level) {
        const std::uint32_t exp = std::uint32_t(stats.values[kExp]), need = row(level) - exp;
        if (rest < need) {
            stats.values[kExp] = exp + rest;
            break;
        }
        stats.values[kExp] = row(level);
        stats.values[kLastExperience] = std::int32_t(need);
        const int step = level_up(stats, exp_next, gains, max_level);
        if (step == 0) break;      // d2d's guard: a level that doesn't move would loop in game.exe too (not reached)
        gained += step;
        rest -= need;
        level = int(stats.get(kLevel));
    }
    return gained;
}

// Stamina a running frame costs outside town (FUN_0057f240, 8.8 fixed):
// CharStats RunDrain x 2, x (armor.txt speed / 10 + 1) for the body armor
// worn, less item_staminadrainpct (stat 154) percent; at least 1.
int stamina_drain(int run_drain, int armor_speed, int slower_pct) {
    int drain = run_drain * 2 * (armor_speed / 10 + 1);
    drain -= slower_pct * drain / 100;
    return std::max(drain, 1);
}

// A frame's stamina regen (FUN_00580500): max >> 8 standing / town
// standing (modes 1 / 5), >> 9 walking (2, 6; walking only above 1.0),
// none running or otherwise unless staminarecoverybonus (stat 28) is 1000+;
// plus bonus percent.
std::int64_t stamina_regen(std::int64_t cur, std::int64_t max, int mode, int bonus) {
    int shift = 8;
    if (mode == 2 || mode == 6) {
        if (mode == 2 && cur < 256) return cur;
        shift = 9;
    } else if (mode != 1 && mode != 5 && bonus < 1000) return cur;
    if (cur >= max) return cur;
    std::int64_t add = max >> shift;
    if (bonus) add += add * bonus / 100;
    return std::min(max, cur + add);
}

// Life Tap (FUN_005c61e0): the striker's life after a hit on the cursed unit, 256ths.

// Life Tap (damagedinmelee / damagedbymissile, aura event func 5,
// FUN_005c61e0): FUN_0057c6c0 raises it on the cursed unit once
// FUN_0057c1e0 has filled the hit (0x57c7f3), before the unit's life goes
// down. Whoever dealt it heals MulDiv(the hit's +8, calc1, 100)
// (FUN_00483360, 0x5c62d7), 256ths: +8 is the physical after resistance,
// the total at +0x4c adds the elements (0x57c3a5..0x57c3c7), so an
// elemental hit heals nothing. Its life (stat 6) is then held
// between 1 and its max (FUN_00625d10); nothing on a hit of 0 or less, or
// when the striker's life or max is 0 or below.
std::int64_t life_tap_life(std::int64_t life_fine, std::int64_t max_fine, int damage_fine, int pct) {
    if (damage_fine <= 0 || life_fine <= 0 || max_fine <= 0) return life_fine;
    const int life = int(std::uint32_t(life_fine) + std::uint32_t(mul_div(damage_fine, pct, 100)));
    return life < 1 ? 1 : std::min<std::int64_t>(life, max_fine);
}

// Iron Maiden (FUN_005c5f50): the +8 of the hit back on the cursed unit, 256ths; none when it hits nothing.

// Iron Maiden (domeleedamage, aura event func 4, FUN_005c5f50): FUN_0057c6c0
// raises it on the cursed unit as its own hit lands (0x57c7e3). Nothing when
// the hit's +8 (its physical after the struck unit's reduction) is 0 or less;
// else a hit back on the cursed unit whose +8 is MulDiv(that, pct, 100)
// (FUN_00483360, 0x5c607e), 256ths: pct is calc1 for a monster that isn't a
// hireling (FUN_0063ee90), else calc2 when it struck a player and calc3 when
// not. Its record carries the skill's ResultFlags | 0x20 and HitClass;
// FUN_0057c6c0 (flag 1) then resists it on the cursed unit (FUN_0057c1e0).
std::optional<int> iron_maiden_fine(bool monster, bool hireling, bool struck_player, int phys_fine, int calc1, int calc2, int calc3) {
    if (phys_fine <= 0) return std::nullopt;
    return mul_div(phys_fine, monster && !hireling ? calc1 : struck_player ? calc2 : calc3, 100);
}

// Thorns (stat 131 thorns_percent, its aura's event FUN_005d10c0, raised as a melee hit lands on its holder): nothing
// at a percent of 0 or less; a player striker or a hireling (FUN_0063ee90) takes (pct + 4) / 8 (0x5d10e3..0x5d1101),
// nothing when that is 0; else a record whose +8 is MulDiv(the hit's +8, pct, 100) (FUN_00483360, 0x5d1122), flags
// 0x4021, +0x60 0x8d, through FUN_0057c6c0 on the striker (its reduction, FUN_0057c1e0). The hit's +8 is its
// physical after the struck unit's reduction, any sign. tools/emu/thorns_aura.py runs it against game.exe
// (tests/test_thorns_aura.cpp).
std::optional<int> thorns_back_fine(int phys_fine, int pct, bool player_or_hireling) {
    if (pct <= 0) return std::nullopt;
    if (player_or_hireling) pct = (pct + 4) / 8;
    if (pct <= 0) return std::nullopt;
    return mul_div(phys_fine, pct, 100);
}


}
