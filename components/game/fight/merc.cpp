// SPDX-License-Identifier: GPL-3.0-or-later
// Fight (fight.hpp): the hireling: its fighter, gear and turn. The rest is in this directory.
#include "fight.hpp"

#include "ai.hpp"
#include "ai/units.hpp"
#include "character.hpp"
#include "gamedata.hpp"
#include "internal.hpp"
#include "level.hpp"
#include "log.hpp"
#include "spawning.hpp"

#include <combat.hpp>
#include <d2s.hpp>
#include <d2s_items.hpp>
#include <melee_reach.hpp>
#include <merc.hpp>
#include <monsters.hpp>
#include <per_level.hpp>
#include <rules.hpp>
#include <skills.hpp>

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstdlib>
#include <format>
#include <memory>
#include <optional>
#include <span>
#include <string>
#include <string_view>
#include <unordered_map>
#include <utility>
#include <vector>

namespace d2d::game {

namespace {

// An aura's passivestat1..5 at its level, a stat set twice keeping the last (FUN_00627150), zeros dropped.
auto aura_passives(const GameData& game_data, const d2d::rules::Skill& skill, int lvl, const d2d::rules::CalcEnv& env, std::size_t stat_count)
    -> std::vector<std::pair<int, int>> {
    std::vector<std::pair<int, int>> entries;
    for (std::size_t k = 0; k < skill.passive_stat.size(); ++k) {
        const int id = skill.passive_stat[k];
        if (id <= 0 || id == d2d::d2s::kLife || std::size_t(id) >= stat_count) continue;
        const int value = d2d::rules::eval_calc(game_data.skills, skill.passive_calc[k], env, skill.id, lvl);
        if (value == 0) continue;
        const auto existing = std::ranges::find(entries, id, &std::pair<int, int>::first);
        if (existing != entries.end()) existing->second = value;
        else entries.emplace_back(id, value);
    }
    return entries;
}

auto merc_env(const Fight::Hero& hero) -> d2d::rules::CalcEnv {
    return { [](int) { return 0; }, [](int) { return 0; }, [](int) { return 0; }, hero.merc_st.level, nullptr };
}

// The merc's enemy auras, its gear's (FUN_0056fe40 -> FUN_0056f7f0, the merc the caster) and its own Hireling.txt
// one its AI runs (an Act 2 merc's Holy Freeze), pulse through FUN_005cf3a0 (0x5cf46d..0x5cf4f5: Holy Fire, Holy
// Shock) and FUN_005d0920 (0x5d0a16..0x5d0a7b: Holy Freeze): passivestat1..5 onto the caster's aurastate list
// (FUN_0056b740 -> FUN_005cedc0), as the player's own (Fight::update_fighters), while mana >= cost (all 0 in
// Skills.txt, so they pass at no mana). One list a state, the higher level's.
auto merc_aura_passives(const GameData& game_data, const Fight::Hero& hero, d2d::rules::StatSum& sum) -> void {
    if (!hero.merc || !hero.merc->alive() || hero.merc->mode == "DT") return;
    std::vector<std::pair<const d2d::rules::Skill*, int>> held;
    const auto hold = [&](const d2d::rules::Skill* skill, int lvl) {
        if (!skill || lvl < 1 || !skill->passive_state.empty()
            || (skill->srvdofunc != ServerDoFunction::kEnemyAura && skill->srvdofunc != ServerDoFunction::kHolyFreeze)
            || hero.merc_mana < d2d::rules::mana_formula(*skill, lvl)) return;
        const auto had = std::ranges::find_if(held, [&](const auto& other) { return other.first->aurastate == skill->aurastate; });
        if (had == held.end()) held.emplace_back(skill, lvl);
        else if (lvl > had->second) *had = { skill, lvl };
    };
    for (const auto& worn : hero.gear_auras)
        if (worn.merc && worn.on()) hold(game_data.skills.get(worn.skill), worn.level);
    for (std::size_t k = 0; k < hero.merc_ids.size(); ++k)
        if (hero.merc_aura > 0 && hero.merc_ids[k] == hero.merc_aura) hold(game_data.skills.get(hero.merc_aura), hero.merc_levels[k]);
    const auto env = merc_env(hero);
    for (const auto& [skill, lvl] : held)
        for (const auto& [id, value] : aura_passives(game_data, *skill, lvl, env, sum.size())) sum[std::size_t(id)] += value;
}

// Whether the merc casts `skill` at `lvl` itself: a gear aura of its own or its AI's.
auto merc_casts(const Fight::Hero& hero, int skill, int lvl) -> bool {
    if (std::ranges::any_of(hero.gear_auras, [&](const Fight::Hero::GearAura& worn) { return worn.merc && worn.on() && worn.skill == skill && worn.level == lvl; }))
        return true;
    for (std::size_t k = 0; k < hero.merc_ids.size(); ++k)
        if (hero.merc_aura > 0 && hero.merc_ids[k] == hero.merc_aura && skill == hero.merc_aura && hero.merc_levels[k] == lvl) return true;
    return false;
}

}  // namespace

// A monster's curse on it (Amplify Damage, Weaken): its stats (curse_stats)
// join its stats (Fight::world drops a spent one each frame, in town too);
// then its potions' states (Fight::world drops a spent one), its own states
// (merc_add_state: their aurastats, merc_foe drops a spent one), and the friendly
// auras on it (FUN_005cf010): its own, the player's, a totem's; their
// aurastats join its stats (Prayer's life heals on a pulse), its own one's
// passivestats over them; last, its enemy auras' passivestats (merc_aura_passives).
auto Fight::merc_state_stats(d2d::rules::StatSum& sum) const -> void {
        using namespace d2d::d2s;
        if (actor->curses[1].skill >= 0) {
            const d2d::rules::CalcEnv env{ [](int) { return 0; }, [](int) { return 0; }, [](int) { return 0; }, actor->merc_st.level, nullptr };
            for (const auto& [id, value] : curse_stats(actor->curses[1], env))
                if (id >= 0 && std::size_t(id) < sum.size()) sum[std::size_t(id)] += value;
        }
        for (const auto& state : actor->merc_potion_states)
            for (const auto& [id, value] : state.stats) if (id >= 0 && std::size_t(id) < sum.size()) sum[std::size_t(id)] += value;
        for (const auto& state : actor->merc_self_states)
            if (const auto* skill = game_data->skills.get(state.skill))
                for (std::size_t i = 0; i < skill->aurastat.size(); ++i)
                    if (const int id = skill->aurastat[i]; id >= 0 && id != kLife && std::size_t(id) < sum.size())
                        sum[std::size_t(id)] += state_stat(*skill, state, i, merc_env(*actor));
        if (actor->merc)
            for (const auto& aura : friendly_auras(actor->merc->unit.x, actor->merc->unit.y, &*actor->merc)) {
                std::vector<std::pair<int, int>> entries;
                for (std::size_t i = 0; i < aura.skill->aurastat.size(); ++i)
                    if (const int id = aura.skill->aurastat[i]; id >= 0 && id != kLife && std::size_t(id) < sum.size())
                        entries.emplace_back(id, d2d::rules::eval_calc(game_data->skills, aura.skill->aura_calc[i], aura.env, aura.skill->id, aura.level));
                // FUN_005cf010 (0x5cf152..0x5cf1cc): the caster's own friendly aura with no passivestate (a Beast's
                // Fanaticism) and its mana (stat 8) over the cost writes passivestat1..5 over the list's same stats.
                if (!aura.by_hero && aura.skill->passive_state.empty() && merc_casts(*actor, aura.skill->id, aura.level)
                    && actor->merc_mana > d2d::rules::mana_formula(*aura.skill, aura.level))
                    for (const auto& [id, value] : aura_passives(*game_data, *aura.skill, aura.level, merc_env(*actor), sum.size())) {
                        const auto existing = std::ranges::find(entries, id, &std::pair<int, int>::first);
                        if (existing != entries.end()) existing->second = value;
                        else entries.emplace_back(id, value);
                    }
                for (const auto& [id, value] : entries) sum[std::size_t(id)] += value;
            }
        merc_aura_passives(*game_data, *actor, sum);
        for (const auto& [id, value] : merc_holy_freeze_stats())
            if (std::size_t(id) < sum.size()) sum[std::size_t(id)] += value;
    }

auto Fight::merc_holy_freeze_stats() const -> std::vector<std::pair<int, int>> {
        if (!actor->merc) return {};
        return holy_freeze_stats(actor->merc_holy_freeze, *actor->merc);
    }

auto Fight::holy_freeze_stats(const Hero::BossAura& list, const Monster& unit) const -> std::vector<std::pair<int, int>> {
        const auto* skill = game_data->skills.get(list.skill);
        if (!skill) return {};
        const d2d::rules::CalcEnv env{ [](int) { return 0; }, [](int) { return 0; }, [](int) { return 0; }, list.monster_level, nullptr };
        std::array<int, 6> values{};
        for (std::size_t i = 0; i < skill->aurastat.size() && i < values.size(); ++i)
            values[i] = d2d::rules::eval_calc(game_data->skills, skill->aura_calc[i], env, skill->id, list.level);
        return d2d::rules::aura_list(skill->aurastat, values, chill_pct(*game_data, unit));   // FUN_0057af30: its coldeffect
    }

// The merc as a striker: its level's stats and its gear's, its hooks in their walk's order (FUN_005c0c30).
auto Fight::merc_fighter() const -> d2d::rules::Fighter {
        using namespace d2d::d2s;
        // Its stats as a unit's (FUN_00572840's base, its worn items'
        // props, sockets and set bonuses summed, as a player's are), read as
        // game.exe reads any unit's:
        // - damage (FUN_0057b420): a two-handed weapon reads stats 0x17 /
        //   0x18, where the level-up put its base damage; a one-handed one or
        //   none 0x15 / 0x16, which it doesn't (1 / 2 at least); the weapon's
        //   own damage and enhanced damage as make_fighter has them;
        // - attack rating (combat.md, a monster's): stat 19 + dex x 5,
        //   x (100 + stat 119) / 100;
        // - defence (FUN_006223f0): stat 31 (its base, its items' own
        //   defence after their enhanced defence) + dex / 4, scaled once by
        //   all its skill_armor_percent (Frozen Armor's, Shout's, an aura's);
        // - resistances: its base + its items', less the difficulty's penalty
        //   (FUN_0057be00 takes it off a player or a hireling: ctx +0x14 0),
        //   DifficultyLevels ResistPenalty in LoD, -100 .. 75 + max-resist
        //   (95 at most).
        // - block (FUN_00622720 for a monster): stat 20 (MonStats ToBlock,
        //   none for a hireling, its shield's block and its items' to-block),
        //   75 at most, only with a shield (FUN_006225f0: never for act3hire,
        //   0x167; no other merc can hold one).
        const auto gear = merc_gear();
        auto sum = gear.sum;
        const auto& weapon_sum = gear.weapon_sum;
        const Item *weapon = gear.weapon, *shield = gear.shield;
        const std::int64_t item_def = gear.item_def, per_level = gear.per_level;
        const auto weapon_info = weapon ? game_data->rules.item_info.find(weapon->code) : game_data->rules.item_info.end();
        if (weapon_info != game_data->rules.item_info.end() && weapon_info->second.two_handed) {
            sum[kSecondaryMinDamage] += actor->merc_st.dmg_min;                  // stats 0x17 / 0x18 (make_fighter reads them, FUN_0057b420)
            sum[kSecondaryMaxDamage] += actor->merc_st.dmg_max;
        }
        sum[kToHit] += actor->merc_st.attack_rating;
        merc_state_stats(sum);
        Stats stats;
        stats.values[kLevel] = actor->merc_st.level;
        stats.values[kStr] = actor->merc_st.str;                         // its own: make_fighter adds the sum's
        stats.values[kDex] = actor->merc_st.dex;
        d2d::rules::ClassGains gains;
        gains.to_hit = 35;                                                // make_fighter's (dex - 7) x 5: a monster's dex x 5
        const std::int64_t bare = actor->merc_st.def + item_def + sum[kArmorClass] + per_level * actor->merc_st.level / 8 + (actor->merc_st.dex + sum[kDex]) / 4;
        std::int64_t pct = merc_cry_stat(kSkillArmorPercent) + sum[kSkillArmorPercent];   // Shout's, Defiance's, its states'
        if (const auto* skill = actor->merc_buff.skill >= 0 ? game_data->skills.get(actor->merc_buff.skill) : nullptr) {
            const d2d::rules::CalcEnv env{ [](int) { return 0; }, [](int) { return 0; }, [](int) { return 0; }, actor->merc_st.level, nullptr };
            for (std::size_t k = 0; k < skill->aurastat.size(); ++k)
                if (skill->aurastat[k] == kSkillArmorPercent)
                    pct += d2d::rules::eval_calc(game_data->skills, skill->aura_calc[k], env, skill->id, actor->merc_buff.level);
        }
        const std::int64_t defense = bare + bare * pct / 100;   // one sum, once (FUN_006223f0 0x622425..0x6224ee)
        const int difficulty = std::clamp(actor->character.header.active_difficulty(), 0, 2);
        const auto penalty = actor->character.header.expansion() ? game_data->resist_penalty[std::size_t(difficulty)] : std::array<std::int64_t, 3>{ 0, -20, -50 }[std::size_t(difficulty)];
        std::array<int, 4> res{};
        constexpr std::array<int, 4> kResStat{ 39, 41, 43, 45 };          // fire, lightning, cold, poison (+1: its max)
        for (std::size_t k = 0; k < 4; ++k)
            res[k] = int(std::clamp<std::int64_t>(actor->merc_st.resist + sum[std::size_t(kResStat[k])] + penalty, -100, std::min<std::int64_t>(75 + sum[std::size_t(kResStat[k] + 1)], 95)));
        // FUN_0057b7d0 reads stat 101 before stat 59 on any unit's record (player_fighter's fighter_stats): Venom's
        // length is all its poison's, else stat 59 over poison_count when that's over 1. A missile's record
        // (FUN_0064a930) takes stat 101 when over 0, else stat 59 as it is.
        auto melee_sum = sum;
        if (sum[kPoisonOverrideLength] > 0) melee_sum[kPoisonLength] = sum[kPoisonOverrideLength];
        else if (sum[kPoisonCount] > 1) melee_sum[kPoisonLength] /= sum[kPoisonCount];
        auto fighter = d2d::rules::make_fighter(game_data->rules, weapon, shield, melee_sum, weapon_sum, stats, gains, int(defense), res);
        fighter.armor = d2d::rules::Fighter::Armor{ bare, pct };   // a boss's Conviction joins `pct` (monster_auras)
        fighter.record_poison_len = int(sum[kPoisonOverrideLength] > 0 ? sum[kPoisonOverrideLength] : sum[kPoisonLength]);
        fighter.record_poison_count = sum[kPoisonOverrideLength] > 0 ? 0 : int(sum[kPoisonCount]);
        for (std::size_t k = 0; k < 4; ++k) {                              // its totals and caps, for a monster's aura (monster_auras)
            fighter.res_total[k] = int(actor->merc_st.resist + sum[std::size_t(kResStat[k])] + penalty);
            fighter.res_max[k] = int(std::min<std::int64_t>(75 + sum[std::size_t(kResStat[k] + 1)], 95));
        }
        // The merc's gear absorb (stats 142 to 149) is read like its resistances: FUN_0057bf10 and the heal-back FUN_0057a980 read the
        // struck unit's stats whatever its type (FUN_0057c6c0's type-1 test is a MonStats flag the hireling rows pass), so a
        // hireling's absorb gear lowers an elemental or magic blow and heals it by what it took (Fight::hurt_side).
        // Its to-hit roll skips the gear's target-defense stats 115 / 116 / 123 / 124: FUN_0057d9b0 calls FUN_0057d8a0 for a
        // player attacker only (type 0); a hireling is type 1 (rules::target_defense).
        fighter.ignore_target_def = fighter.target_def_pct = fighter.demon_tohit = fighter.undead_tohit = 0;
        fighter.sias = int(sum[kAttackRate]);                              // stat 68 from its gear's properties, its curse, its potions and the auras on it
        fighter.block = 0;
        if (const auto found = shield && actor->merc_npc && actor->merc_npc->hc_idx != 0x167 ? game_data->rules.item_base.find(shield->code) : game_data->rules.item_base.end();
            found != game_data->rules.item_base.end())
            fighter.block = int(std::clamp<std::int64_t>(found->second.block + sum[kToBlock], 0, 75));
        if (const int row = actor->merc ? actor->merc->type : -1; row >= 0 && std::size_t(row) < game_data->monsters.types.size()) fighter.monster_crit = game_data->monsters.types[std::size_t(row)].crit;
        fighter.hook_order = hit_hook_order(true);
        return fighter;
    }

auto Fight::merc_gear(const Hero& hero) const -> MercGear { return worn_gear(hero.character.merc_items, hero.merc_st.level); }

// A monster unit's worn items (a merc's, a Shadow's). FUN_00623c80 turns a two-handed class's swinging weapon's list
// on and the other's off (FUN_00627910) as an attack mode starts: `hands` keeps only `swinging` of the hands' weapons,
// none for a kick's record.
auto Fight::worn_gear(const std::vector<d2d::d2s::Item>& items, int unit_level, Hands hands, const d2d::d2s::Item* swinging) const -> MercGear {
        using namespace d2d::d2s;
        MercGear gear;
        auto add = [](d2d::rules::StatSum& into, const std::vector<ItemProp>& props) {
            for (const auto& prop : props) if (prop.stat >= 0 && std::size_t(prop.stat) < into.size()) into[std::size_t(prop.stat)] += prop.value;
        };
        for (const auto& item : items) {
            if (item.location != item_location::kEquipped) continue;
            if (hands != Hands::both && (item.slot == body_location::kRightArm || item.slot == body_location::kLeftArm) && (hands == Hands::none || &item != swinging))
                if (const auto info = game_data->rules.item_info.find(item.code); info != game_data->rules.item_info.end() && info->second.kind == 2) continue;
            add(gear.sum, item.props);
            for (const auto& socketed : item.socketed_items) add(gear.sum, socket_props(*game_data, item, socketed));
            add(gear.sum, set_bonus_props(*game_data, items, item));
            std::int64_t enhanced_defense = 0;
            auto own = item.props;                        // its sockets' too (Pul's ac%)
            for (const auto& socketed : item.socketed_items) for (const auto& prop : socket_props(*game_data, item, socketed)) own.push_back(prop);
            for (const auto& prop : own) {
                if (prop.stat == kArmorPercent) enhanced_defense += prop.value;
                if (prop.stat == kArmorPerLevel) gear.per_level += prop.value;
            }
            if (item.defense > 0) gear.item_def += item.defense * (100 + enhanced_defense) / 100;
            if (item.slot != body_location::kRightArm && item.slot != body_location::kLeftArm) continue;
            const auto info = game_data->rules.item_info.find(item.code);
            const auto found = game_data->rules.item_base.find(item.code);
            if (info == game_data->rules.item_info.end() || found == game_data->rules.item_base.end()) continue;
            if (info->second.kind == 2 && (!gear.weapon || item.slot == body_location::kRightArm)) gear.weapon = &item;
            if (info->second.kind == 1 && found->second.block > 0) gear.shield = &item;
        }
        if (gear.weapon) {
            add(gear.weapon_sum, gear.weapon->props);
            for (const auto& socketed : gear.weapon->socketed_items) add(gear.weapon_sum, socket_props(*game_data, *gear.weapon, socketed));
        }
        // A hireling is a monster (unit type 1): op 2 takes its level too (FUN_00626200 0x6262bc).
        const auto maxima = d2d::rules::add_per_level(gear.sum, unit_level);
        gear.life_per_level = maxima.life;
        gear.mana_per_level = maxima.mana;
        return gear;
    }

auto Fight::merc_cry_stat(int stat) const -> int {
        const auto* skill = actor->merc_cry.skill >= 0 ? game_data->skills.get(actor->merc_cry.skill) : nullptr;
        if (!skill) return 0;
        const d2d::rules::CalcEnv env{ [](int) { return 0; }, [](int) { return 0; }, [](int) { return 0; }, actor->merc_st.level, nullptr };
        int sum = 0;
        for (std::size_t k = 0; k < skill->aurastat.size(); ++k)
            if (skill->aurastat[k] == stat) sum += d2d::rules::eval_calc(game_data->skills, skill->aura_calc[k], env, skill->id, actor->merc_cry.level);
        return sum;
    }

auto Fight::merc_max_life() const -> int {
        // Its level-up life (stat 7) + its items' maxhp and hp per level (216,
        // op 2: in 256ths, an eighth a level), the items' maxhp percent (76) on
        // the level-up's. No vitality share: ItemStatCost op 9 (FUN_00626200)
        // adds CharStats' life per point for a player (unit type 0) only.
        const auto gear = merc_gear();
        const std::int64_t whole = actor->merc_st.life + gear.sum[d2d::d2s::kMaxLife]
                                 + std::int64_t(actor->merc_st.life) * (gear.sum[d2d::d2s::kMaxLifePercent] + merc_cry_stat(d2d::d2s::kMaxLifePercent)) / 100;
        return int(std::max<std::int64_t>((whole * 256 + gear.life_per_level) >> 8, 1));
    }

// Stat 9 (d2d_unit_max_mana, FUN_00625d60): FUN_00572840 writes none for a hireling, so only its items' maxmana and
// mana per level (217, op 2) hold any; their maxmana percent (77) is of that own 0.
auto Fight::merc_max_mana() const -> std::int64_t {
        const auto gear = merc_gear();
        return std::max<std::int64_t>(gear.sum[d2d::d2s::kMaxMana] * 256 + gear.mana_per_level, 0);
    }

// FUN_0057aa00 (d2d_unit_mana_back): stat 8 + the points, at most stat 9; nothing for points < 1, no dead test.
// Besides its leech only a monster's mana drain (unit_drain_heal) and its Redemption (redemption_pulse) move a
// merc's: a non-player's cast costs nothing (FUN_0056bfe0), mana after kill is a player killer's alone (FUN_005c0130,
// 0x5c0145) and a healer fills a merc's life alone (FUN_00578ca0).
auto Fight::merc_mana_back(int points) -> void {
        if (points < 1 || !actor->merc) return;
        actor->merc_mana = std::min(merc_max_mana(), actor->merc_mana + points);
    }

// FUN_005ce1b0: the row from FUN_00645f00 for a unit not a player (0x645f17..0x645f5c): magicarrow (0x1b) at its
// stat 157's value when that's over 0, else explodingarrow (0x29) at stat 158's, else none, and then the skill's
// srvmissilea (+0x48, rogue1) at the skill's level. tools/emu/merc_shot.py runs it.
// 0x4e2c20: the client's.
auto Fight::merc_shot(const d2d::rules::Skill& skill, int magic, int exploding, int skill_lvl) const -> MercShot {
        const auto row = [&](std::string_view name, int row_level) {
            const auto found = game_data->missiles.find(std::string(name));
            return found != game_data->missiles.end() ? MercShot{ &found->second, row_level } : MercShot{};
        };
        if (magic > 0) return row("magicarrow", magic);
        if (exploding > 0) return row("explodingarrow", exploding);
        return skill.srvmissilea.empty() ? MercShot{} : row(skill.srvmissilea, skill_lvl);
    }

// A think's move as a path by its type (FUN_00649970) from subtile
// (from_x, from_y): the cells to walk, empty when none. Type 7 found empty
// takes the wall pather (FUN_005a6290: 0xf); 5 and 6 are the side walk
// (rules::side_path, a pet's circle round its owner: FUN_005ecbc0), with none.
auto move_route(const Level& level, const UnitState& unit, int from_x, int from_y, const d2d::rules::MercMove& move, const Crowd& crowd)
    -> std::vector<std::pair<float, float>> {
    auto centre = [](int subtile) { return (float(subtile) + 0.5f) / 5; };
    auto blocked = [&](int x, int y) { return level.unit_blocked(centre(x), centre(y), unit.shape) || crowd.at(centre(x), centre(y), &unit); };
    const int steps = move.steps ? move.steps : 5;
    std::vector<std::pair<int, int>> points;
    if (move.type == 7) {
        points = d2d::rules::player_path(from_x, from_y, move.x, move.y, 0, false, blocked, steps);
        if (points.empty()) points = d2d::rules::wall_path(from_x, from_y, move.x, move.y, steps, false, blocked);
    } else if (move.type == 1) points = d2d::rules::search_path(from_x, from_y, move.x, move.y, false, blocked);
    else if (move.type == 0xf) points = d2d::rules::wall_path(from_x, from_y, move.x, move.y, steps, false, blocked);
    else if (move.type == 5 || move.type == 6) points = d2d::rules::side_path(from_x, from_y, move.x, move.y, steps, move.type == 5 ? 2 : -2, blocked);
    else points = d2d::rules::monster_path(from_x, from_y, move.x, move.y, false, blocked, steps);
    std::vector<std::pair<float, float>> route;
    std::pair last{ from_x, from_y };
    for (const auto& point : points)
        if (point != last) { route.emplace_back(centre(point.first), centre(point.second)); last = point; }
    return route;
}

// A unit put at the free spot nearest (x, y) cells (FUN_00554ea0 ->
// FUN_0064e7b0, its size, mask 0x1c09); none: it stays.
void put_near(const Level& level, const Crowd& crowd, UnitState& unit, float x, float y) {
    if (const auto spot = free_spot_near(level, crowd, &unit, int(std::floor(x * 5)), int(std::floor(y * 5)), unit.shape.size, 0x1c09)) {
        unit.x = Fine::centre(spot->first); unit.y = Fine::centre(spot->second);
    }
}

// A pet's or the merc's think mode 3 (FUN_005e3930): a spot in the owner's
// room (FUN_0054dc40: up to 20 tries inside its rect less a subtile each
// side, on the room's seed, each where MonStats class 0x16b fits:
// FUN_005b2f20 radius -1, test only, spawn_spot), then put_near it.
// False when no try fits.
bool room_teleport(const GameData& game_data, const Level& level, const Crowd& crowd, Spawning& spawning, UnitState& unit) {
    if (spawning.room_level != &level) return false;
    auto& in_play = spawning.levels[spawning.room_level];
    if (!keep_camp_seeds(game_data, level, in_play)) return false;   // the builder's busy: the next think
    const auto room = spawning.room < 0 ? std::nullopt : level_room(level, std::size_t(spawning.room));
    if (!room || std::size_t(spawning.room) >= in_play.room_seeds.size()) return false;
    for (int tries = 0; tries < 20; ++tries) {
        auto& seed = in_play.room_seeds[std::size_t(spawning.room)];
        const int x = room->x * 5 + 1 + seed(room->width * 5 - 1), y = room->y * 5 + 1 + seed(room->height * 5 - 1);
        if (int fit_x = 0, fit_y = 0; !spawn_spot(game_data, level, crowd, &in_play, 0x16b, x, y, -1, spawning.room, fit_x, fit_y)) continue;
        put_near(level, crowd, unit, (float(x) + 0.5f) / 5, (float(y) + 0.5f) / 5);
        return true;
    }
    return false;
}

auto Fight::merc_near(const Hero& hero) const -> bool {
        const auto& unit = actor->merc->unit;
        return std::abs(unit.x - hero.player.x) < 30 && std::abs(unit.y - hero.player.y) < 30;
    }

auto Fight::merc_gives() -> void {
        const auto& unit = actor->merc->unit;
        for (const Hero* hero : heroes) {
            const bool given = std::ranges::contains(actor->merc_given, hero->id);
            if (merc_near(*hero) && !given) {
                actor->merc_given.push_back(hero->id);
                actor->merc_pierce_idx = std::uint32_t(int(std::floor(unit.x * 5)) + int(std::floor(unit.y * 5))) & 0xffffu;
            } else if (!merc_near(*hero) && given) std::erase(actor->merc_given, hero->id);
        }
    }

// The merc's turn. Hits use its attack rating against the monster's
// defense and its damage. Killed, it plays its death and is gone (the
// save's merc is dead until resurrected).

// Standing, at its think (MonAI Hireable, rules::hireable_think) it
// follows the player, wanders, stands or fights the foe its search
// finds (FUN_005ddc30): the attack think and its skill pick
// (rules::merc_attack, FUN_005e5050 / FUN_005e4d30). A walk or run
// ends with a think at once (FUN_005a8030).
// The merc's hireable_think, fed its view of its owner, footsteps and target.
auto Fight::merc_turn(std::uint32_t now_ms, float /* elapsed: a turn is a frame */, const Crowd& crowd, bool town) -> void {
        auto& unit = actor->merc->unit;
        unit.turns_on = true;                                        // a monster unit's turn, a step a frame (turn_frame)
        if (!unit.walking) turn_frame(unit);
        merc_gives();
        // Its rate in an attack or cast mode is a monster unit's (FUN_00623f50, rules::monster_mode_rate: stat 93 diminished + stat 68,
        // 15..175, of a 100 base; SC stat 105, 175 at most) on its own stats. Its weapon's stat 68 is minus the weapon's speed (FUN_00557ab0
        // 0x557d58, tools/emu/item_speed.py). An SQ skill (Jab) attacks by its UseAttackRate, on game.exe's
        // default AnimData record (FUN_00620f00 for mode 14: speed 256; tools/emu/sq_record.py).
        // other_animrate (stat 69, FUN_00623f50 0x624336): a boss's Holy Freeze list's. NU is such a mode too
        // (its row at 0x6e8b90 / 0x6e8cd0 flags nothing), its rate set as the mode is (FUN_00624390 0x6244de).
        const auto other_rated = [&] {
            actor->merc->anim_pct = 0;
            for (const auto& [id, value] : merc_holy_freeze_stats()) if (id == d2d::d2s::kOtherAnimRate) actor->merc->anim_pct += value;
        };
        const auto rated = [&] {
            const auto fighter = merc_fighter();
            actor->merc->skill = actor->merc_skill;
            actor->merc->props.ias = fighter.ias;
            actor->merc->props.fcr = fighter.fcr;
            actor->merc->attack_pct = fighter.sias - fighter.wsm;
            other_rated();
        };
        // FUN_005539b0 files the mode's end on the tick its last frame is past.
        const auto attack_length_ms = [&](std::string_view mode) {
            const auto& timing = game_data->npc_timing(*actor->merc_npc, mode);
            const int frames = int(timing.frames ? timing.frames : timing.cof_frames);
            if (frames <= 0) return timing.length_ms();
            return std::uint32_t(d2d::rules::frame_tick(frames, 0, std::max(mode_rate(*game_data, *actor->merc, mode), 1))) * 40;
        };
        const auto set = [&](std::string_view mode) {
            actor->merc->mode = mode; unit.mode_ms = now_ms; unit.walking = mode == "WL" || mode == "RN";
            unit.rate_pct = 0;
            actor->merc->scheduled_action_ms.reset();
            if (mode == "NU") {
                other_rated();
                unit.rate_pct = anim_rate_pct(*game_data, *actor->merc, mode);
            } else if (!unit.walking && mode != "GH") {
                rated();
                unit.rate_pct = anim_rate_pct(*game_data, *actor->merc, mode);
                actor->merc->scheduled_action_ms = now_ms + action_due_ms(*game_data, *actor->merc, mode);
            }
            // Stat 0x148 + 1 for each client sent its turn to NU (FUN_00597e20's mode 1 branch, a call a client from FUN_00598220).
            if (mode == "NU") actor->merc_pierce_idx += std::uint32_t(std::ranges::count_if(heroes, [&](const Hero* hero) { return merc_near(*hero); }));
            if (!unit.walking) unit.path.clear();
            // The merc's FHR is its items' (merc_fighter): no 1.14d Skills.txt aurastat or passivestat
            // is item_fastergethitrate (stat 99), so no state of its changes it.
            actor->merc->mode_until = mode == "NU" || unit.walking ? 0
                : mode == "GH"                                  ? now_ms + d2d::game::get_hit_ms(game_data->npc_timing(*actor->merc_npc, mode), merc_fighter().fhr)
                                                                : now_ms + attack_length_ms(mode);
        };
        if (actor->merc->mode == "GH" || actor->merc->mode == "DT") actor->merc_seq = nullptr;   // struck or dying: the sequence is cut
        if (actor->merc_buff.skill >= 0 && now_ms >= actor->merc_buff.until) actor->merc_buff = {};
        if (actor->merc_cry.skill >= 0 && now_ms >= actor->merc_cry.until) { actor->merc_cry = {}; actor->merc->hit_points = std::min(actor->merc->hit_points, merc_max_life()); }
        if (actor->merc->mode == "DT") {
            // FUN_0057d9b0 rolls to-hit on whatever unit pointer it's given, dead or not (no mode
            // test): the merc's corpse keeps its own seed in game.exe past this point, the same as a
            // dropped pet's (Fight::pets_turn), so an in-flight missile it owns must keep one too.
            if (now_ms >= actor->merc->mode_until) {
                std::shared_ptr<d2d::rules::Rng> retained;
                // Missile::by_merc alone doesn't say whose merc, in co-op (missiles is the whole fight's, every
                // hero's): Missile::caster (launch's actor->id) picks out this hero's own.
                for (auto& missile : missiles)
                    if (missile.by_merc && missile.caster == actor->id && !missile.owner_unit_seed) {
                        if (!retained) retained = std::make_shared<d2d::rules::Rng>(actor->merc->seed);
                        missile.owner_unit_seed = retained;
                    }
                merc_lost();
            }
            return;
        }
        if (actor->merc->mode == "KB") { if (d2d::game::knock_slide(*actor->merc, now_ms)) return; set("GH"); }   // knocked back, then its get-hit (as a monster's)
        if (actor->merc->mode == "GH") { if (now_ms < actor->merc->mode_until) return; set("NU"); actor->merc->next_act = now_ms; }
        const auto valid_target = [&] {
            return actor->merc_target >= 0 && std::size_t(actor->merc_target) < monsters.size();
        };
        const auto mode_live = [](const Monster& mon) {
            return !mon.gone && mon.mode != "DT" && mon.mode != "DD";
        };
        const auto bin_base = [&](std::size_t bin_id) -> int {
            if (bin_id < game_data->mon_bin.size()) return int(game_data->mon_bin[bin_id]);
            return game_data->mon_bin.empty() ? int(bin_id) : -1;
        };
        const auto* type_info = actor->merc->type >= 0 && std::size_t(actor->merc->type) < game_data->monsters.types.size()
                              ? &game_data->monsters.types[std::size_t(actor->merc->type)] : nullptr;
        auto sub = [](float cells) { return int(std::floor(cells * 5)); };
        auto centre = [](int subtile) { return (float(subtile) + 0.5f) / 5; };
        // FUN_00622c40(merc, target, extra): FUN_00641530's distance within MeleeRng + extra + 1 and no 0x804 wall on
        // the line (at 0 or less always, a tentacle or its head within MeleeRng + 8). The think asks with 0.
        const auto in_melee = [&](const Monster& target, int extra) {
            if (!type_info) return false;
            const int at_x = sub(unit.x), at_y = sub(unit.y), foe_x = sub(target.unit.x), foe_y = sub(target.unit.y);
            const auto* target_type = target.type >= 0 && std::size_t(target.type) < game_data->monsters.types.size()
                                    ? &game_data->monsters.types[std::size_t(target.type)] : nullptr;
            const int target_size = target_type ? target_type->size : 0;
            const int target_base = target_type ? target_type->base : -1;
            const bool tentacle = target_base >= 0 && (target_base == bin_base(0x102) || target_base == bin_base(0x105));
            const auto wall804 = [&](int wall_x, int wall_y) { return level->blocked(centre(wall_x), centre(wall_y), 0x804); };
            return d2d::rules::melee_reach(d2d::rules::unit_distance(foe_x - at_x, foe_y - at_y, type_info->size, target_size),
                                           type_info->melee_rng, tentacle, extra,
                                           [&] { return d2d::rules::sight_blocked(at_x, at_y, type_info->size, foe_x, foe_y, target_size, wall804); });
        };
        // The blow lands in reach as a monster's does: FUN_0057ec10 and FUN_0057d4f0 ask FUN_00622c40 with `extra` 3 for
        // an attacker of type 1 (0x57ec82, 0x57d577), on the plain blow's record (FUN_005a5490, from the action event
        // FUN_005a7670) and in Attack's, Bash's, Stun's and Jab's dos (do 1 0x56f1da, do 2 0x56f44a, do 7 0x5db3f8).
        // Out of it FUN_0057d4f0 drops the record and nothing lands (tools/emu/merc_hit_reach.py).
        constexpr int kMonsterBlowExtra = 3;
        if (actor->merc_seq && actor->merc->mode != "NU" && actor->merc->mode != "WL" && actor->merc->mode != "RN") {   // an SQ skill: a hit at each event-1 frame
            const auto frame_ms = sequence_step_ms(unit.rate_pct);
            const int reached = std::min(int((now_ms - unit.mode_ms) / frame_ms), int(actor->merc_seq->size()) - 1);
            for (; actor->merc_seq_done <= reached; ++actor->merc_seq_done) {
                if ((*actor->merc_seq)[std::size_t(actor->merc_seq_done)].event != 1) continue;
                if (actor->merc_skill >= 0) unit.cast_light = 0;
                if (!valid_target()) continue;
                auto& target = monsters[std::size_t(actor->merc_target)];
                const auto* skill = actor->merc_skill >= 0 ? game_data->skills.get(actor->merc_skill) : nullptr;
                if (mode_live(target) && in_melee(target, kMonsterBlowExtra)) {
                    const auto swing_with = skill ? skill_swing(*skill, std::max(actor->merc_skill_level, 1), merc_calc_env(), false) : d2d::rules::Swing{};
                    merc_strike(std::size_t(actor->merc_target), swing_with, now_ms);
                }
            }
            if (now_ms < actor->merc->mode_until) return;
            actor->merc_seq = nullptr;
            set("NU");
            actor->merc->next_act = now_ms;
        }
        if (actor->merc->mode != "NU" && actor->merc->mode != "WL" && actor->merc->mode != "RN") {   // an attack: its skill (or blow) on the action frame
            const bool action_due = now_ms >= actor->merc->scheduled_action_ms.value_or(unit.mode_ms + game_data->npc_timing(*actor->merc_npc, actor->merc->mode).action_ms());
            if (action_due && actor->merc_skill >= 0 && actor->merc->mode != "GH" && actor->merc->mode != "DT") unit.cast_light = 0;
            if (!actor->merc->struck && valid_target() && action_due) {
                actor->merc->struck = true;
                auto& target = monsters[std::size_t(actor->merc_target)];
                const auto* skill = actor->merc_skill >= 0 ? game_data->skills.get(actor->merc_skill) : nullptr;
                const Caster caster{ unit.x, unit.y, std::max(actor->merc_skill_level, 1), actor->merc_target, target.unit.x, target.unit.y, true };
                if (skill && skill->srvdofunc != ServerDoFunction::kAttack && missile_skill(*skill)) fire(*skill, now_ms, caster);
                else if (skill && spot_skill(*skill)) spot(*skill, now_ms, caster);
                else if (skill && self_cast(*skill)) {                    // Frozen Armor: its state on the merc for auralen frames
                    const int length = d2d::rules::eval_calc(game_data->skills, skill->auralen, merc_calc_env(), skill->id, caster.level);
                    // An item's state of its group (Chilling Armor) goes off (FUN_0056c740), as merc_add_state takes this one off.
                    const int group = state_group(skill->aurastate);
                    std::erase_if(actor->merc_self_states, [&](const SelfState& state) {
                        const auto* other = game_data->skills.get(state.skill);
                        return state.skill == skill->id || (group != 0 && other && state_group(other->aurastate) == group);
                    });
                    actor->merc_buff = { skill->id, caster.level, length > 0 ? now_ms + std::uint32_t(length) * 40 : ~0u };
                }
                else {
                const float dx = target.unit.x - unit.x, dy = target.unit.y - unit.y, distance = std::max(std::hypot(dx, dy), 0.01f);
                const auto& worn = merc_gear().sum;
                const auto shot = skill && skill->srvdofunc == ServerDoFunction::kRogueMissile
                                ? merc_shot(*skill, int(worn[d2d::d2s::kItemMagicArrow]), int(worn[d2d::d2s::kItemExplosiveArrow]), caster.level) : MercShot{};
                if (shot.info) {                                            // RogueMissile (do 110): its shot at the foe
                    const auto& missile_info = *shot.info;
                    const float speed = missile_speed(missile_info, shot.level);
                    Missile missile{ &missile_info, unit.x, unit.y, dx / distance * speed, dy / distance * speed, missile_facing(unit.x, unit.y, dx, dy), now_ms, now_ms + std::uint32_t(missile_info.range) * 40, {} };
                    missile.aim_at = { target.unit.x, target.unit.y };
                    const auto fighter = merc_fighter();                    // its bow's damage and attack rating with its gear
                    missile.min = fighter.min; missile.max = fighter.max; missile.attack_rating = fighter.attack_rating; missile.level = shot.level; missile.friendly = true; missile.caster = actor->id; missile.by_merc = true;
                    // A row with a Skill (magicarrow: Magic Arrow) carries that skill's damage at the level (FUN_0064b860, row +0x194).
                    if (const auto* row_skill = skill_named(missile_info.skill)) missile.skill = row_skill->id;
                    seed_pierce(missile, true);                             // FUN_0059f940: the maker's, for every missile of a Pierce row
                    seed_made(missile);
                    missiles.push_back(std::move(missile));
                } else if (mode_live(target) && in_melee(target, kMonsterBlowExtra)) {
                    // A melee skill (Bash, Stun; Jab only off its sequence) builds
                    // its hit as the player's do (skill_swing) at the merc's skill
                    // level. act2hire's Jab plays seq_act2guardjab above, a hit at
                    // each of its two event-1 rows.
                    const auto swing_with = skill ? skill_swing(*skill, std::max(actor->merc_skill_level, 1), merc_calc_env(), false) : d2d::rules::Swing{};
                    merc_strike(std::size_t(actor->merc_target), swing_with, now_ms);
                }
                }
            }
            if (now_ms < actor->merc->mode_until) return;
            set("NU");
            actor->merc->next_act = now_ms;
        }
        const int size = actor->merc_npc->size_x > 0 ? actor->merc_npc->size_x : 1;
        // The attack think's two tests on a foe: its gap (merc_gap) and in melee (FUN_00622c40). FUN_005e5050 runs at
        // the foe while the gap is over 2 or it isn't in melee, so the run ends by the same two: a looser one (the
        // cells between their centres) stopped a run the next think set off again, and the merc stood there.
        // `range` is Inferno's reach (FUN_006416d0).
        struct FoeReach { int gap = 0, range = 0; bool melee = false; };
        const auto foe_reach = [&](const Monster& target) {
            const int at_x = sub(unit.x), at_y = sub(unit.y), foe_x = sub(target.unit.x), foe_y = sub(target.unit.y);
            const auto* target_type = target.type >= 0 && std::size_t(target.type) < game_data->monsters.types.size()
                                    ? &game_data->monsters.types[std::size_t(target.type)] : nullptr;
            const int target_size = target_type ? target_type->size : 0;
            return FoeReach{ .gap = d2d::rules::merc_gap(at_x, at_y, size, foe_x, foe_y), .range = d2d::rules::unit_range(foe_x - at_x, foe_y - at_y, type_info->size, target_size), .melee = in_melee(target, 0) };
        };
        if ((actor->merc->mode == "WL" || actor->merc->mode == "RN") && actor->merc_chase) {       // at a foe: in reach (or it's gone), think again
            bool done = !valid_target() || !mode_live(monsters[std::size_t(actor->merc_target)]);
            if (!done) {
                const FoeReach reach = foe_reach(monsters[std::size_t(actor->merc_target)]);
                done = reach.gap <= 2 && reach.melee;
            }
            if (done) {
                set("NU");
                actor->merc_chase = false;
                actor->merc->next_act = now_ms;
            }
        }
        if (actor->merc->mode == "WL" || actor->merc->mode == "RN") {                    // velocitypercent: the move's pace
            // MonStats Velocity in WL and RN (FUN_00621360, +0x32) x the walk %, at least 25 (FUN_00623f50): its
            // velocitypercent, which starts at 75 as any monster unit's (FUN_00555230's type-1 case, 0x5553a0 ->
            // FUN_00574250 -> FUN_00573cb0's SetStat(0x43, 0x4b) at 0x573f16), + its think's pace, + its gear's
            // faster run/walk (stat 96, FUN_00621740's 150 v / (150 + v)), + the velocitypercent its states put on
            // stat 0x43: a friendly aura's it stands in (Vigor, do 65's aurastats through FUN_005cedc0) and a
            // monster's curse on it (Decrepify), as on the player (update_fighters), and a boss's Holy Freeze list on it.
            int states_pct = 0;
            for (const auto& [id, value] : merc_holy_freeze_stats()) if (id == d2d::d2s::kVelocityPercent) states_pct += value;
            for (const auto& aura : friendly_auras(unit.x, unit.y, &*actor->merc))
                for (std::size_t k = 0; k < aura.skill->aurastat.size(); ++k)
                    if (aura.skill->aurastat[k] == d2d::d2s::kVelocityPercent)
                        states_pct += d2d::rules::eval_calc(game_data->skills, aura.skill->aura_calc[k], aura.env, aura.skill->id, aura.level);
            if (actor->curses[1].skill >= 0 && now_ms < actor->curses[1].until) {   // in town merc_foe doesn't drop a spent one
                const d2d::rules::CalcEnv curse_env{ [](int) { return 0; }, [](int) { return 0; }, [](int) { return 0; }, actor->merc_st.level, nullptr };
                for (const auto& [id, value] : curse_stats(actor->curses[1], curse_env)) if (id == d2d::d2s::kVelocityPercent) states_pct += value;
            }
            // Its armor's and shield's own velocitypercent, as the player's (FUN_00557ab0; a monster unit wears it the same: tools/emu/item_speed.py).
            for (const auto& item : actor->character.merc_items)
                if (item.location == d2d::d2s::item_location::kEquipped) states_pct -= armor_speed(*game_data, item);
            const int velocity = type_info ? type_info->velocity : 6;
            const UnitState* foe = actor->merc_chase && valid_target() ? &monsters[std::size_t(actor->merc_target)].unit : nullptr;
            const int frw = d2d::rules::effective_speed(int(merc_gear().sum[d2d::d2s::kFasterMoveVelocity]), 150);
            if (walk_on(*level, unit, path_velocity(velocity, std::max(kMonsterVelocityPct + actor->merc->move_pct + frw + states_pct, 25)), crowd, foe)) return;
            set("NU");
            actor->merc_chase = false;
            actor->merc->next_act = now_ms;                                      // a walk's end thinks at once (FUN_005a8030)
        }
        if (actor->merc->mode != "NU" || now_ms < actor->merc->next_act) return;
        const int merc_x = sub(unit.x), merc_y = sub(unit.y);
        // The foe (FUN_005ddc30, second_target).
        int target_gap = 0x7fffffff;
        actor->merc_target = second_target(*game_data, *level, crowd, unit, size, monsters, town, target_gap);
        if (actor->merc_target < 0) target_gap = -1;
        // State 0x3c is decrepify: a monster's curse on the merc (actor->curses[1]).
        const auto* curse = game_data->skills.get(actor->curses[1].skill);
        const bool slowed = curse && now_ms < actor->curses[1].until && curse->auratarget == "decrepify";
        d2d::rules::MercView view{ .cls = actor->merc_npc->hc_idx, .x = merc_x, .y = merc_y, .size = size, .mode = d2d::rules::kMonsterNeutral,
                                   .owner_x = sub(actor->player.x), .owner_y = sub(actor->player.y), .owner_mode = actor->owner_mode,
                                   .end_x = sub(actor->player.goal_x),   // +0x18, SP3: the target the path was worked out to
                                   .end_y = sub(actor->player.goal_y),
                                   .ring = actor->footsteps, .cursor = actor->footstep_cursor,
                                   .on_bit40 = level->blocked(unit.x, unit.y, 0x40), .town = town, .target = target_gap, .slowed = slowed };
        auto area_at = [&](int from_x, int from_y, int x, int y) { return int(area_id_at(*game_data, *level, centre(from_x), centre(from_y), centre(x), centre(y))); };   // FUN_0061b130
        std::vector<std::pair<float, float>> route;
        auto try_move = [&](const d2d::rules::MercMove& move) {
            route = move_route(*level, unit, merc_x, merc_y, move, crowd);
            return !route.empty();
        };
        using Kind = d2d::rules::MercAct::Kind;
        const auto act = d2d::rules::hireable_think(view, actor->merc->seed, area_at, try_move);
        const int aidel = type_info && type_info->diff[std::size_t(std::clamp(actor->character.header.active_difficulty(), 0, 2))].aidel > 0
                              ? type_info->diff[std::size_t(std::clamp(actor->character.header.active_difficulty(), 0, 2))].aidel : 15;
        actor->merc_chase = false;
        if (act.kind == Kind::moved) {
            set(act.move.mode == d2d::rules::kMonsterRun ? "RN" : "WL");
            unit.path = route; unit.goal_x = centre(act.move.x); unit.goal_y = centre(act.move.y);
            unit.budget = 0x14; unit.path_points = int(route.size()); unit.to_unit = false;
            actor->merc->move_pct = act.move.pct;
        } else if (act.kind == Kind::stand) {
            actor->merc->next_act = now_ms + std::uint32_t(act.frames) * 40;
        } else if (act.kind == Kind::failed) {
            actor->merc->next_act = now_ms + std::uint32_t(aidel) * 40;
        } else if (act.kind == Kind::teleport) {
            // FUN_005e3930 mode 3: room_teleport, then it stands 5.
            room_teleport(*game_data, *level, crowd, spawning, unit);
            actor->merc->next_act = now_ms + 5 * 40;
        } else if (act.kind == Kind::attack && valid_target() && type_info) {
            // The attack think (FUN_005e5050) and its skill pick (FUN_005e4d30).
            // FUN_005dead0 takes the row's mode directly; A1 below only replaces a missing COF.
            const auto& target = monsters[std::size_t(actor->merc_target)];
            const int foe_x = sub(target.unit.x), foe_y = sub(target.unit.y), difficulty = std::clamp(actor->character.header.active_difficulty(), 0, 2);
            const auto* skill1 = skill_named(type_info->skill[0]);
            const FoeReach reach = foe_reach(target);
            d2d::rules::MercFightView fight_view{ .cls = actor->merc_npc->hc_idx, .level = actor->merc_st.level, .aip1 = type_info->diff[std::size_t(difficulty)].aip[0],
                .gap = reach.gap, .distance = reach.range,
                .melee = reach.melee,
                .row = d2d::rules::hireling_row(game_data->rules, actor->character.header.expansion(), actor->character.header.merc_type, actor->merc_st.level), .ids = actor->merc_ids, .levels = actor->merc_levels,
                .skill1 = skill1 ? skill1->id : -1, .sk1mode = monster_mode(type_info->sk_mode[0], 4),
                .owner_x = sub(actor->player.x), .owner_y = sub(actor->player.y) };
            for (std::size_t k = 0; k < actor->merc_ids.size(); ++k) {
                const auto* skill = game_data->skills.get(actor->merc_ids[k]);
                fight_view.aura[k] = skill && skill->aura;
                fight_view.running[k] = actor->merc_ids[k] > 0 && (actor->merc_ids[k] == actor->merc_aura || (actor->merc_ids[k] == actor->merc_buff.skill && now_ms < actor->merc_buff.until));
            }
            auto move = [&](int kind, int x, int y) {
                if (kind == 2) {                                      // FUN_005ded00: a run at the foe
                    if (!set_off(*level, unit, target.unit.x, target.unit.y, true, crowd)) return false;
                    set("RN");                                        // a run keeps its path
                    actor->merc->move_pct = 0; actor->merc_chase = true;
                    return true;
                }
                if (!try_move({ .x = x, .y = y })) return false;
                set("WL");
                unit.path = route; unit.goal_x = centre(x); unit.goal_y = centre(y);
                unit.budget = 0x14; unit.path_points = int(route.size()); unit.to_unit = false;
                actor->merc->move_pct = 0;
                return true;
            };
            using AttackKind = d2d::rules::MercAttack::Kind;
            const auto attack = d2d::rules::merc_attack(fight_view, actor->merc_growth, merc_x, merc_y, foe_x, foe_y, actor->merc->seed, move);
            if (attack.kind == AttackKind::failed) actor->merc->next_act = now_ms + std::uint32_t(aidel) * 40;
            else if (attack.kind == AttackKind::stand) actor->merc->next_act = now_ms + std::uint32_t(attack.frames) * 40;
            else if (attack.kind == AttackKind::aura) {
                actor->merc_aura = attack.skill;
                d2d::log::info("the merc starts its aura {}", attack.skill);
                actor->merc->next_act = now_ms + 10 * 40;
            } else if (attack.kind == AttackKind::skill || attack.kind == AttackKind::swing) {
                actor->merc_skill = attack.kind == AttackKind::skill ? attack.skill : -1;
                actor->merc_skill_level = 0;
                for (std::size_t k = 0; k < actor->merc_ids.size(); ++k) if (actor->merc_ids[k] == actor->merc_skill) actor->merc_skill_level = actor->merc_levels[k];
                if (skill1 && actor->merc_skill == skill1->id && actor->merc_skill_level == 0) actor->merc_skill_level = type_info->sk_lvl[0];
                if (const auto* started = game_data->skills.get(actor->merc_skill)) {   // its castoverlay (FUN_004c6140)
                    start_cast_overlay(*started, false, actor->merc->one_shots, now_ms);
                    light_monster_cast(*actor->merc, *started);
                }
                const auto mode = attack.kind == AttackKind::swing || attack.mode < 0 || attack.mode >= 16 ? std::string_view("A1") : kMonsterModes[std::size_t(attack.mode)];
                turn_to(unit, target.unit.x.subtile(), target.unit.y.subtile());   // a monster unit's turn (FUN_006485f0)
                actor->merc_seq = nullptr;
                if (attack.kind == AttackKind::skill && attack.mode == 14)   // SQ: the sequence its MonStats slot for the skill names
                    for (std::size_t slot = 0; slot < type_info->skill.size(); ++slot)
                        if (const auto* slot_skill = skill_named(type_info->skill[slot]); slot_skill && slot_skill->id == actor->merc_skill)
                            if (const auto found = game_data->mon_seqs.find(type_info->sk_mode[slot]); found != game_data->mon_seqs.end() && !found->second.empty()) {
                                actor->merc_seq = &found->second;
                                actor->merc_seq_done = 0;
                            }
                const std::string_view played = actor->merc_seq ? std::string_view(actor->merc_seq->front().mode) : mode;
                set(game_data->npc_timing(*actor->merc_npc, played).directions ? played : std::string_view("A1"));
                if (actor->merc_seq) {
                    const auto* started_skill = game_data->skills.get(actor->merc_skill);
                    unit.rate_pct = anim_rate_pct(*actor->merc, "SQ", started_skill && started_skill->use_attack_rate);
                    actor->merc->mode_until = now_ms + std::uint32_t(actor->merc_seq->size()) * sequence_step_ms(unit.rate_pct);
                }
                actor->merc->struck = false;
            }
        }
    }

}  // namespace d2d::game
