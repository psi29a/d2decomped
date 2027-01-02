// SPDX-License-Identifier: GPL-3.0-or-later
#include "units.hpp"

#include <combat.hpp>
#include <gamedata.hpp>
#include <level_ids.hpp>
#include <monsters.hpp>
#include <uniques.hpp>

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <vector>

namespace d2d::game {

Fine::operator float() const {
    float cells = float(std::int32_t(raw)) / (65536.f * 5);
    while (int(std::floor(cells * 5)) > subtile()) cells = std::nextafter(cells, cells - 1);
    while (int(std::floor(cells * 5)) < subtile()) cells = std::nextafter(cells, cells + 1);
    return cells;
}

d2d::rules::MonStats Monster::swing_stats() const {
    static constexpr std::array<int, 6> kRandType{ -2, 0, 1, 4, 2, 3 };   // kind -> d2d's El type (fire, ltng, cold, pois, mag)
    auto swung = classic_stats();
    if (const int more = !classic && align == 0 && difficulty > 0 ? d2d::rules::player_swing_128ths(players) : 0; more > 0) {
        for (int* value : { &swung.a1_min, &swung.a1_max, &swung.a2_min, &swung.a2_max, &swung.s1_min, &swung.s1_max, &swung.to_hit, &swung.to_hit2, &swung.to_hit_s1 })
            *value += *value * more / 128;
        for (auto& element : swung.elements)
            for (int* value : { &element.min, &element.max, &element.dur }) *value += *value * more / 128;
    }
    for (std::size_t element = 0; element < swung.elements.size(); ++element)
        if (auto& swung_element = swung.elements[element]; swung_element.mode == swing_mode) {
            if (!element_on[element]) { swung_element = {}; continue; }
            swung_element.pct = 100;
            if (swung_element.type == -3) {
                swung_element.type = kRandType[std::size_t(std::clamp(rand_kind[element], 0, 5))];
                if (swung_element.type == 2 && swung_element.dur == 0) swung_element.dur = 25;
            }
        }
    // MonUMod 14's hook 0 (FUN_005a3b50) runs after the swing's stats and puts stat 0x13 at level + 50 (at most 90).
    if (spc_to_hit > 0) swung.to_hit = swung.to_hit2 = swung.to_hit_s1 = spc_to_hit;
    return swung;
}

d2d::rules::MonStats Monster::classic_stats() const {
    auto cut = stats;
    if (classic) d2d::rules::classic_swing(cut, difficulty, row_align);
    return cut;
}

auto Monster::curse_and_states() const -> std::vector<SkillState> {   // its curse, then its other states
    std::vector<SkillState> all{ curse };
    all.insert(all.end(), states.begin(), states.end());
    return all;
}

bool Monster::ally_not_interact(const GameData& game_data, int in_level) const {
    if (d2d::rules::level_ids::is_town(in_level) || type < 0 || std::size_t(type) >= game_data.monsters.types.size()) return false;
    const auto& type_info = game_data.monsters.types[std::size_t(type)];
    return !type_info.al_sel && (type_info.no_sel || align == 2);
}

int Monster::block_chance(const GameData& game_data) const {
    if (type < 0 || std::size_t(type) >= game_data.monsters.types.size()) return 0;
    const auto& type_info = game_data.monsters.types[std::size_t(type)];
    if (!type_info.no_shield_block && !game_data.shield_code(npc.comp[7])) return 0;
    return std::min(type_info.diff[std::size_t(std::clamp(difficulty, 0, 2))].to_block, 75);
}

d2d::rules::Target Monster::target(const GameData& game_data) const {
    const auto diff_idx = std::size_t(std::clamp(difficulty, 0, 2));
    if (type < 0 || std::size_t(type) >= game_data.monsters.types.size()) {
        std::array<int, 6> res{};
        for (std::size_t i = 0; i < 6; ++i) res[i] = boss_res[i] + gear_res[i];
        d2d::rules::Target built{ hit_points, stats.hit_points, stats.armor_class, stats.level, 0, res, 100,
                                  crush_divisor(game_data), false, false, life_fine(),
                                  game_data.life_steal_divisor[diff_idx], game_data.mana_steal_divisor[diff_idx] };
        built.special = boss != d2d::rules::Boss::none && boss != d2d::rules::Boss::minion;
        built.boss = false;
        built.superunique = boss == d2d::rules::Boss::superunique;
        built.hireling = is_hireling(game_data);
        return built;
    }
    const auto& type_info = game_data.monsters.types[std::size_t(type)];
    const auto& per_difficulty = type_info.diff[diff_idx];
    auto res = per_difficulty.res;
    for (std::size_t i = 0; i < 6; ++i) res[i] += boss_res[i] + gear_res[i];
    d2d::rules::Target built{ hit_points, stats.hit_points, stats.armor_class, stats.level, block_chance(game_data), res, per_difficulty.drain,
                              crush_divisor(game_data), type_info.undead, type_info.demon, life_fine(),
                              game_data.life_steal_divisor[diff_idx], game_data.mana_steal_divisor[diff_idx] };
    built.special = boss != d2d::rules::Boss::none && boss != d2d::rules::Boss::minion;
    built.boss = type_info.boss_column;
    built.superunique = boss == d2d::rules::Boss::superunique;
    built.hireling = is_hireling(game_data);
    return built;
}

bool Monster::is_hireling(const GameData& game_data) const {
    static constexpr std::array<std::size_t, 5> kHirelingBins{ 0x10f, 0x152, 0x167, 0x230, 0x231 };
    if (type < 0) return false;
    if (game_data.mon_bin.empty()) return std::ranges::any_of(kHirelingBins, [&](std::size_t bin_id) { return type == int(bin_id); });
    return std::ranges::any_of(kHirelingBins, [&](std::size_t bin_id) {
        return bin_id < game_data.mon_bin.size() && type == int(game_data.mon_bin[bin_id]);
    });
}

int Monster::crush_divisor(const GameData& game_data) const {
    if (is_hireling(game_data)) return 10;
    const bool boss_row = type >= 0 && std::size_t(type) < game_data.monsters.types.size()
                       && game_data.monsters.types[std::size_t(type)].boss_column;
    const bool superunique = boss == d2d::rules::Boss::superunique;
    const int divisor = boss_row || superunique ? 8 : 4;
    return divisor + divisor * d2d::rules::player_life_pct(std::max(players, 1)) / 100;
}

void Foe::struck_by(int blow_class, bool monster_crit) {
    if (monster_crit && !d2d::rules::crit_mark(blow_class)) flashed = d2d::rules::kDoubleDamage;
    hit_class = blow_class; if (!blows.empty()) blows.back().hit_class = blow_class;
}

void Foe::take(const d2d::rules::Taken& taken, int striker) {
    blocked = blocked || taken.blocked;
    hits += taken.hit ? 1 : 0;
    if (taken.hit && striker >= 0) striker_id = striker;
    if (taken.hit) {
        Blow blow{ taken.damage, 0, taken.elemental > 0 || taken.poison > 0, taken.physical, taken.elemental, taken.poison > 0, taken.frac, taken.raw, fighter.dr_pct, fighter.dr_flat };
        for (std::size_t type = 0; type < blow.parts.size(); ++type)
            if (type != 3) blow.parts[type] = { taken.element_raw[type], taken.element_dealt[type], type < fighter.res.size() ? fighter.res[type] : fighter.res_magic, taken.element_raw[type] > 0 || taken.element_moved[type] > 0 ? taken.element_fine[type] : d2d::rules::StruckBlow::kNoFine,
                                   fighter.absorb_pct[type], fighter.absorb_flat[type], taken.element_took[type], taken.element_moved[type] };
        blow.mdr = fighter.mdr;
        blow.sum = taken.sum;
        blow.striker = striker;
        blow.struck_event = taken.struck_event;
        blow.life_drain_fine = taken.life_drain_fine; blow.mana_drain_fine = taken.mana_drain_fine; blow.stamina_drain_fine = taken.stamina_drain_fine;
        blows.push_back(blow);
        mana_burn += taken.mana_drain_fine;
        stamina_drain += taken.stamina_drain_fine;
        if (taken.stun_ticks > 0) stun_ticks = taken.stun_ticks;   // FUN_0057aae0 sets a new length each record: the last one stands
    }
    damage += taken.damage; frac += taken.frac; physical += taken.physical; elemental += taken.elemental;
    crush_fine += taken.crush_fine;
    if (taken.poison > 0 && taken.poison >= poison) { poison = taken.poison; poison_ticks = taken.poison_ticks; }   // the stronger (FUN_0057ac50)
    chill_ticks = std::max(chill_ticks, taken.chill_ticks);
}

}  // namespace d2d::game
