// SPDX-License-Identifier: GPL-3.0-or-later
#include "per_level.hpp"

#include "combat.hpp"

#include <cstddef>
#include <cstdint>
#include <span>

namespace d2d::rules {

namespace {

// ItemStatCost's op 2 rows, in ID order (op base `level` for all, no op stat2 / stat3):
// the source, its op stat1, op param, and the source's ValShift (+0x18).
constexpr PerLevelRow kPerLevelRows[] = {
    { 216, 7, 3, 8 },     // item_hp_perlevel -> maxhp
    { 217, 9, 3, 8 },     // item_mana_perlevel -> maxmana
    { 220, 0, 3, 0 },     // item_strength_perlevel -> strength
    { 221, 2, 3, 0 },     // item_dexterity_perlevel -> dexterity
    { 222, 1, 3, 0 },     // item_energy_perlevel -> energy
    { 223, 3, 3, 0 },     // item_vitality_perlevel -> vitality
    { 224, 19, 1, 0 },    // item_tohit_perlevel -> tohit: halves
    { 225, 119, 1, 0 },   // item_tohitpercent_perlevel -> item_tohit_percent
    { 226, 55, 3, 0 },    // item_cold_damagemax_perlevel -> coldmaxdam
    { 227, 49, 3, 0 },    // item_fire_damagemax_perlevel -> firemaxdam
    { 228, 51, 3, 0 },    // item_ltng_damagemax_perlevel -> lightmaxdam
    { 229, 58, 3, 0 },    // item_pois_damagemax_perlevel -> poisonmaxdam
    { 230, 43, 3, 0 },    // item_resist_cold_perlevel -> coldresist
    { 231, 39, 3, 0 },    // item_resist_fire_perlevel -> fireresist
    { 232, 41, 3, 0 },    // item_resist_ltng_perlevel -> lightresist
    { 233, 45, 3, 0 },    // item_resist_pois_perlevel -> poisonresist
    { 234, 149, 3, 0 },   // item_absorb_cold_perlevel -> item_absorbcold
    { 235, 143, 3, 0 },   // item_absorb_fire_perlevel -> item_absorbfire
    { 236, 145, 3, 0 },   // item_absorb_ltng_perlevel -> item_absorblight
    { 237, 147, 3, 0 },   // item_absorb_pois_perlevel -> item_absorbmagic (sic)
    { 238, 78, 3, 0 },    // item_thorns_perlevel -> item_attackertakesdamage
    { 239, 79, 3, 0 },    // item_find_gold_perlevel -> item_goldbonus
    { 240, 80, 3, 0 },    // item_find_magic_perlevel -> item_magicbonus
    { 241, 28, 3, 0 },    // item_regenstamina_perlevel -> staminarecoverybonus
    { 242, 11, 3, 0 },    // item_stamina_perlevel -> maxstamina
    { 243, 121, 3, 0 },   // item_damage_demon_perlevel -> item_demondamage_percent
    { 244, 122, 3, 0 },   // item_damage_undead_perlevel -> item_undeaddamage_percent
    { 245, 123, 1, 0 },   // item_tohit_demon_perlevel -> item_demon_tohit
    { 246, 124, 1, 0 },   // item_tohit_undead_perlevel -> item_undead_tohit
    { 247, 136, 3, 0 },   // item_crushingblow_perlevel -> item_crushingblow
    { 248, 135, 3, 0 },   // item_openwounds_perlevel -> item_openwounds
    { 249, 137, 3, 0 },   // item_kick_damage_perlevel -> item_kickdamage
    { 250, 141, 3, 0 },   // item_deadlystrike_perlevel -> item_deadlystrike
};

constexpr int kMaxLife = 7, kMaxMana = 9, kMaxStamina = 11;

}  // namespace

// FUN_00626200's op 2 (0x6262bc..0x626328), for a stat list whose unit is a
// player or monster (list +8 type 0 / 1): the base (`level`, FUN_00624f60 on the
// unit's own list) >> the base's ValShift (0), and when that's over 0 and the
// source's total (the whole unit's: every item's, summed first) isn't 0, adds
// (total x base) >> op param (IMUL, SAR) to the target's total. FUN_006266c0
// stores each total so (FUN_00625150) and recomputes the targets (+0x58), and
// FUN_00625480 reads them back: what the damage, attack rating, block, resist
// and the rest read.
// Item stats are << ValShift in memory. maxhp, maxmana and maxstamina are kept in
// 256ths: 216 / 217 (ValShift 8) land there whole, 242 (ValShift 0) as 256ths, so
// stamina per level adds a point per 256 of its value x level / 8 (bugs.md).
// Not in op 11's base: the max life / mana % (76 / 77) take the no-op sum
// (FUN_00624fe0, ECX at 0x626658). In 32 bits as game.exe has them: the
// source's memory value and the level are dwords, their product wraps.
// tools/emu/per_level_op.py runs FUN_00626200 on the cases test_per_level checks.
PerLevelMaxima add_per_level(StatSum& sum, std::int64_t level) {
    PerLevelMaxima maxima;
    const auto base = std::int32_t(std::uint32_t(level));
    if (base <= 0) return maxima;
    for (const auto& row : kPerLevelRows) {
        const auto total = std::int32_t(std::uint32_t(sum[std::size_t(row.source)]) << row.value_shift);
        if (total == 0) continue;
        const std::int32_t added = std::int32_t(std::uint32_t(total) * std::uint32_t(base)) >> row.shift;
        switch (row.target) {
        case kMaxLife: maxima.life += added; break;
        case kMaxMana: maxima.mana += added; break;
        case kMaxStamina: maxima.stamina += added; break;
        default: sum[std::size_t(row.target)] += added; break;
        }
    }
    return maxima;
}

std::span<const PerLevelRow> per_level_rows() { return kPerLevelRows; }

}  // namespace d2d::rules
