// SPDX-License-Identifier: GPL-3.0-or-later
// Fight (fight.hpp): pets: their foes, walks, thinks and casts. The rest is in this directory.
#include "fight.hpp"

#include "ai.hpp"
#include "ai/units.hpp"
#include "character.hpp"
#include "cues.hpp"
#include "gamedata.hpp"
#include "internal.hpp"
#include "level.hpp"
#include "log.hpp"
#include "monster_shows.hpp"
#include "montypes.hpp"

#include <combat.hpp>
#include <compcode.hpp>
#include <d2s.hpp>
#include <d2s_items.hpp>
#include <item_price.hpp>
#include <level_ids.hpp>
#include <melee_reach.hpp>
#include <merc.hpp>
#include <missiles.hpp>
#include <monsters.hpp>
#include <pets.hpp>
#include <rules.hpp>
#include <shadows.hpp>
#include <skills.hpp>
#include <uniques.hpp>

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstdlib>
#include <functional>
#include <memory>
#include <optional>
#include <span>
#include <string>
#include <string_view>
#include <tuple>
#include <unordered_map>
#include <utility>
#include <vector>

namespace d2d::game {

void apply_monster_foe_poison(Monster& target, int poison, int poison_ticks, std::uint32_t now_ms);   // strike.cpp: FUN_0057ac50's one-at-a-time rule

namespace {

// How far off (cells) the dead foe a revived pet's think holds with no monster about.
constexpr float kNoFoeOff = 1000.f;

// A pet's walk % (stat 0x43): velocitypercent from 75, as any monster unit's (FUN_00573cb0, 0x573f16; merc_turn),
// + its think's pace, its own velocitypercent and its buffs' (Burst of Speed's on a Shadow) and `run_pct`; at
// least 25 (FUN_00623f50, 0x62414e).
int pet_walk_pct(const Fight::Pet& pet, int run_pct) {
    return std::max(kMonsterVelocityPct + run_pct + pet.monster.move_pct + pet.speed_pct + Fight::pet_buff_stat(pet, d2d::d2s::kVelocityPercent), 25);
}

// FUN_00622c40(pet, foe, extra) for a pet and its foe (a monster `foe_type`, or a player: -1, size 2 by
// FUN_00620510): FUN_00641530's distance from the pet's own SizeX (the Raven's 0) within its MonStats2 MeleeRng +
// extra + 1 (FUN_00622870) and no wall of mask 0x804 on the line (FUN_00622aa0); at 0 or less always, a tentacle or
// its head (BaseId 0x102 / 0x105) under MeleeRng + 8, no line asked. Nothing in it reads the owner.
bool pet_reaches(const GameData& game_data, const Level* level, const Monster& pet, const UnitState& foe, int foe_type, int extra) {
    if (!level || pet.type < 0 || std::size_t(pet.type) >= game_data.monsters.types.size()) return false;
    constexpr int kPlayerSize = 2;
    const auto& type_info = game_data.monsters.types[std::size_t(pet.type)];
    const auto* foe_info = foe_type >= 0 && std::size_t(foe_type) < game_data.monsters.types.size() ? &game_data.monsters.types[std::size_t(foe_type)] : nullptr;
    const int foe_size = foe_type < 0 ? kPlayerSize : foe_info ? foe_info->size : 0;
    const auto bin_row = [&](std::size_t bin_id) {
        if (bin_id < game_data.mon_bin.size()) return int(game_data.mon_bin[bin_id]);
        return game_data.mon_bin.empty() ? int(bin_id) : -1;
    };
    const bool tentacle = foe_info && foe_info->base >= 0 && (foe_info->base == bin_row(0x102) || foe_info->base == bin_row(0x105));
    const int at_x = pet.unit.x.subtile(), at_y = pet.unit.y.subtile(), foe_x = foe.x.subtile(), foe_y = foe.y.subtile();
    const auto wall804 = [&](int wall_x, int wall_y) { return level->blocked((float(wall_x) + 0.5f) / 5, (float(wall_y) + 0.5f) / 5, 0x804); };
    return d2d::rules::melee_reach(d2d::rules::unit_distance(foe_x - at_x, foe_y - at_y, type_info.size, foe_size), type_info.melee_rng, tentacle,
                                   extra, [&] { return d2d::rules::sight_blocked(at_x, at_y, type_info.size, foe_x, foe_y, foe_size, wall804); });
}

// Does a pet's blow reach its foe? A pet is a monster (unit type 1), so its blow lands as any monster's:
// FUN_0057ec10 and FUN_0057d4f0 ask FUN_00622c40(pet, foe, 3) (0x57ec82, 0x57d577), whoever owns it. Out of reach
// FUN_0057d4f0 drops the blow's record (0x57d670) and nothing lands. Each melee pet's swing is FUN_005ddf90(4, foe),
// no skill (NecroPet 0x5e4a5b, the wolves 0x5ed1d3 / 0x5ed677, the Grizzly 0x5ed93d, the Raven 0x5ecdda): its action
// event FUN_005a7670 runs FUN_005a5490 then FUN_0057d4f0 (0x5a7792); the Grizzly's Maul (BearSmite, do 2
// FUN_0056f1f0) runs FUN_0057d4f0 at 0x56f44a (tools/emu/pet_hit_reach.py).
bool blow_reaches(const GameData& game_data, const Level* level, const Monster& pet, const UnitState& foe, int foe_type) {
    constexpr int kMonsterBlowExtra = 3;
    return pet_reaches(game_data, level, pet, foe, foe_type, kMonsterBlowExtra);
}

// Is a pet's foe in melee, as its think reads it? FUN_00622c40(pet, foe, 0), which FUN_005dd7f0 hands out at
// 0x5ddc0f with the pet as the searcher: from the pre-think FUN_005b1650 case 2 (0x5b16b9, into AI control +0x18:
// the Raven reads it at 0x5ecd4e) and through FUN_005dde50 (NecroPet 0x5e495d, the Spirit Wolf 0x5ed00d, Fenris
// 0x5ed3cd, the Grizzly 0x5ed89d); FUN_005ddc30 (a second foe) at 0x5ddcda; Fenris (0x5ed5ef), the Cycle of Life
// (0x5eca22) and the Shadow Master (0x5ec594, 0x5ec5d0) ask it themselves. A foe behind a wall isn't in melee: the
// think walks at it (tools/emu/pet_think_melee.py).
bool think_melee(const GameData& game_data, const Level* level, const Monster& pet, const UnitState& foe, int foe_type) {
    return pet_reaches(game_data, level, pet, foe, foe_type, 0);
}

// Whether game.exe rates and draws the pet as a player class (FUN_00645270 in FUN_00623f50 / FUN_00624390: a held
// state of States gfxtype 2): the Valkyrie's 0x5d (valkyrie), which its do sets (FUN_005dc1e0, 0x5dc32f), and the
// aurastate of the others' summoning skill (the Decoy's dopplezon, a Shadow's shadowwarrior / shadowmaster).
std::optional<std::size_t> player_look(const GameData& game_data, const Fight::Pet& pet) {
    if (pet.mirror) return 6;   // Shadow Warrior and Shadow Master
    const auto* summoning = game_data.skills.get(pet.skill);
    if (!summoning) return std::nullopt;
    if (summoning->srvdofunc == d2d::rules::ServerDoFunction::kValkyrie) return 0;
    const auto state = summoning->aurastate.empty() ? game_data.states.end() : game_data.states.find(summoning->aurastate);
    if (state == game_data.states.end() || state->second.gfx_type != 2) return std::nullopt;
    return std::size_t(std::clamp(state->second.gfx_class, 0, 6));
}

// FUN_00645460: a skill's kind, Skills.txt range — none 0, h2h 1, rng 2,
// both 1, 2 when the unit's composite holds a bow or crossbow
// (FUN_0064f460: weapon class 1 / 7, of the unit's own inventory +0x60).
// A Shadow's is its MonEquip gear (Pet::gear), the Assassin's class.
int skill_kind(const d2d::rules::Skill& skill, bool missile_weapon) {
    if (skill.range == "both") return missile_weapon ? 2 : 1;
    return skill.range == "h2h" ? 1 : skill.range == "rng" ? 2 : 0;
}
bool missile_weapon(const GameData& game_data, const GameData::Appearance& look) {
    constexpr int kAssassin = 6;
    const auto weapon = game_data.comp.empty() ? std::string_view{} : d2d::compcode::weapon_class(kAssassin, game_data.comp, look[5], look[6], look[7]);
    return weapon == "bow" || weapon == "xbw";
}

// Skills.txt charclass as FUN_00645040's class (7: none).
int skill_class(const d2d::rules::Skill& skill) {
    static constexpr std::array<std::string_view, 7> kClasses{ "ama", "sor", "nec", "pal", "bar", "dru", "ass" };
    const auto found = std::ranges::find(kClasses, std::string_view(skill.cls));
    return found == kClasses.end() ? 7 : int(found - kClasses.begin());
}

// A pet's own regeneration, its unit event 3 (FUN_005a6920, rules::regen_event) as monster_dots runs it for the
// monsters: from the frame after a hurt (pet_hurt), its stat 0x4a (rules::monster_regen of the life it was made with,
// FUN_00573cb0) onto its life each frame, the event over once that passes its max life; under state 0x34 the event
// ends without a gain (0x5a695c returns before it files itself again). tools/emu/pet_regen.py runs both.
// Poisoned (state 2, FUN_0057ac50: its list's stat 0x4a is minus the poison a frame, and it files the event for the
// next frame), FUN_0063a750 takes the base regeneration off: the rate is the poison's alone, and state 0x34 doesn't
// stop a falling rate (0x5a695c). A rate of 0 ends the event; life stays 0..max, and at 0 the pet dies. Under a point
// of life the poison takes nothing in a town or out of a room (`town`: FUN_0061ab00, tools/emu/pet_poison_town.py).
// A hit on it comes first in a frame: FUN_005414d0 runs the event classes 2 (missiles), 0 (players), 1 (monsters)
// by unit type (0x6e0b9c: player 0, monster 1, object 3, missile 2, item 4), each class's untimed list then its
// timed bucket, where a node goes at the tail (FUN_005416b0), so in filing order. A missile's hit is a class 2
// event, ahead of the pet's; a monster's swing was filed at its mode's start, before the pet's event 3 (refiled
// each frame for the next), unless its action frame is the frame after. The hit refiles event 3 a frame on
// (pet_hurt), so a pet hit this frame gains nothing (pets_regen runs after the missiles' blows: tick.cpp).
// Preventheal and open wounds (state 0x34 by stat 117, 0x3e by stat 135) come only from a player's hits
// (FUN_0057d810, FUN_005bfe60), and a pet's strikers in d2d's games are monsters (a player strikes only players and
// monsters): it keeps neither.
void pet_regen(const GameData& game_data, Monster& monster, bool town, std::uint32_t now_ms) {
    if (monster.regen_from == 0 || now_ms < monster.regen_from || !monster.alive()) return;
    const bool poisoned = now_ms < monster.poison_until && monster.poison_rate > 0;
    const int poison = poisoned ? int(std::lround(monster.poison_rate * 256 * 40)) : 0;   // poison_rate: points a ms
    const auto frame = d2d::rules::regen_event(monster.life_fine(), monster.max_life_fine(), monster.stats.regen - poison, monster.stats.regen,
                                               poisoned, now_ms < monster.no_heal_until, town);
    monster.set_life_fine(frame.life);
    if (!frame.filed) monster.regen_from = 0;
    if (monster.hit_points <= 0 && monster.life_frac <= 0) { monster.hit_points = 0; monster.life_frac = 0; set_mode(game_data, monster, "DT", now_ms); }
}

// Bone Prison's pieces carry MonUMod 15, partydead (FUN_005c5bc0 -> FUN_005a4850): one that dies with a monster for
// its group's owner (FUN_0058f0d0; the later pieces', the first) takes every piece of that owner's group and the owner
// with it (FUN_005a2d10: FUN_0058f380 -> FUN_005a2cc0, then FUN_005a7e60 mode 0, no credit). The first piece's owner is
// the Necromancer, not a monster, so it falls alone (FUN_0058f380 walks a monster owner's list only); so does a later
// one whose first is gone (FUN_00552f60 finds no owner by its id).
// A piece that ends by its time dies before the check (pets_turn), so the rest fall the same frame.
void prison_falls(std::vector<Fight::Pet>& pets, const GameData& game_data, std::uint32_t now_ms) {
    for (auto& pet : pets) {
        if (pet.monster.alive() || pet.monster.party_owner < 0) continue;
        const int owner = std::exchange(pet.monster.party_owner, -1);
        if (std::ranges::none_of(pets, [&](const Fight::Pet& other) { return other.monster.id == owner; })) continue;
        for (auto& other : pets)
            if (&other != &pet && (other.monster.party_owner == owner || other.monster.id == owner)) {
                other.monster.party_owner = -1;
                if (other.monster.alive()) { other.monster.hit_points = 0; other.monster.life_frac = 0; set_mode(game_data, other.monster, "DT", now_ms); }
            }
    }
}

// FUN_005541b0: a monster is live when not gone and not in DT/DD (mode-only, no HP test).
bool mode_live(const Monster& unit) { return !unit.gone && unit.mode != "DT" && unit.mode != "DD"; }

// FUN_005541b0 + unit flag 0x04 (FUN_00451f30 in FUN_005dc970, inline shift in FUN_005dca70).
bool mode_attackable(const Monster& unit) {
    return mode_live(unit) && unit.killable && !unit.buried && !unit.aloft && !unit.riding && !unit.rising;
}

}  // namespace

// FUN_005eab20 by name: may a Shadow (MonStats row `type_info`, raised by
// `summoning`) have the skill? One that summons nothing, or neither this
// monster nor the Shadow's pettype.
bool shadow_may_have(const d2d::rules::Skill* skill, const d2d::rules::MonType& type_info, const d2d::rules::Skill& summoning) {
    if (!skill) return false;
    if (skill->summon.empty()) return true;
    if (skill->summon == type_info.id) return false;
    return skill->pettype.empty() || skill->pettype != summoning.pettype;
}

// Clay Golem's damagedinmelee event (func 27, FUN_005c6760), on a pet whose summoning skill hooks it:
// each monster whose melee blow landed on the pet this frame (its foe's landed_by) is slowed
// (rules::clay_slow, put_slow).
auto Fight::clay_slows(const Pet& pet, const Foe& foe, std::uint32_t now_ms) -> void {
        // FUN_005c4470 hooks the summoning skill's own aura events (0x5c48ce..0x5c4931): only a pet whose skill
        // carries damagedinmelee func 27 (Clay Golem's) has it; the value is its whole item_slow, gear's too.
        const auto* skill = game_data->skills.get(pet.skill);
        if (pet.slow == 0 || !skill) return;
        bool hooked = false;
        for (std::size_t event = 0; event < skill->aura_event.size(); ++event)
            hooked = hooked || (skill->aura_event[event] == "damagedinmelee" && skill->aura_event_func[event] == 27);
        if (!hooked) return;
        for (const int striker : foe.landed_by)
            if (const int found = monster_index(striker); found >= 0 && monsters[std::size_t(found)].alive()) {
                auto& struck = monsters[std::size_t(found)];
                if (const int slow = d2d::rules::clay_slow(pet.slow, 1, struck.target(*game_data).special)) put_slow(*game_data, struck, slow, now_ms);
            }
    }

auto Fight::pet_foe(Pet& pet) const -> Foe {
        const auto swung = pet.monster.classic_stats();                 // a revived one's swing in a classic game
        auto fighter = d2d::rules::simple_fighter(swung.a1_min, swung.a1_max, swung.to_hit,
                                                  pet.monster.stats.armor_class * (100 + pet_buff_stat(pet, d2d::d2s::kSkillArmorPercent) + pet_buff_stat(pet, d2d::d2s::kArmorPercent)) / 100);   // Shout's / Cloak's
        static constexpr std::array<int, 4> kResists{ d2d::d2s::kFireResist, d2d::d2s::kLightningResist, d2d::d2s::kColdResist, d2d::d2s::kPoisonResist };
        // Fade's on a Shadow; a monster's: -100 the least, no cap below immunity (FUN_0057be00, as monster_foe's).
        for (std::size_t k = 0; k < 4; ++k) { fighter.res_total[k] = pet.res[k] + pet_buff_stat(pet, kResists[k]); fighter.res[k] = std::max(fighter.res_total[k], -100); }
        // A monster's aura on it: a base of 100 or more takes a fifth (add_resist). FUN_005c3540 reads the base stats alone
        // (FUN_006253b0): the MonStats row's (FUN_00573cb0), plus a Shadow's passives (FUN_005c4470; none reach 100 on a
        // resist an aura lowers); Summon Resist's list (FUN_005c40d0) and the gear are not in it.
        fighter.res_monster = true;
        const auto& own_res = game_data->monsters.types[std::size_t(pet.monster.type)].diff[std::size_t(pet.monster.difficulty)].res;
        for (std::size_t k = 0; k < 4; ++k) fighter.res_base[k] = own_res[2 + k];
        fighter.res_magic = std::max(game_data->monsters.types[std::size_t(pet.monster.type)].diff[std::size_t(pet.monster.difficulty)].res[1]
                                     + pet_buff_stat(pet, d2d::d2s::kMagicResist), -100);   // its ResMa, the same
        fighter.thorns_pct = pet.thorns;                             // Iron Golem's thorns
        // Its physical resistance: its own ResDm plus its buffs' and a curse's (Fade, Amplify Damage), -100 the least, no cap
        // (FUN_0057be00; the 50 cap is a player's).
        fighter.dr_pct = std::max(game_data->monsters.types[std::size_t(pet.monster.type)].diff[std::size_t(pet.monster.difficulty)].res[0]
                                  + pet_buff_stat(pet, d2d::d2s::kDamageResist), -100);
        fighter.prime_evil_pct = 400;                                // a player's pet, not a hireling, under a prime evil's blow (FUN_0057c060)
        const auto& type_info = game_data->monsters.types[std::size_t(pet.monster.type)];
        const bool still = type_info.velocity == 0 && type_info.run == 0 && pet.ranged >= 0;   // a Hydra, like a trap, isn't there to hit
        Foe foe{ pet.monster.unit.x, pet.monster.unit.y, pet.monster.stats.level,
                 pet.monster.alive() && pet.monster.mode != "DT" && pet.shot_skill < 0 && !still && !pet.untargetable && pet.where == level,
                 pet.monster.unit.walking, std::move(fighter) };
        foe.pet = true; foe.size = type_info.size; foe.threat = type_info.threat; foe.id = pet.monster.id; foe.listed = pet.listed; foe.room_stamp = pet.monster.unit.room_stamp;
        foe.seed = &pet.monster.seed;
        monster_foe_props(*game_data, pet.monster, foe);
        foe.life_pct = pet.monster.life_pct();
        const auto& own = type_info.diff[std::size_t(pet.monster.difficulty)].res;
        std::array<int, 5> res{ own[0] + pet_buff_stat(pet, d2d::d2s::kDamageResist), own[1] };
        for (std::size_t k = 0; k < 3; ++k) res[k + 2] = pet.res[k] + pet_buff_stat(pet, kResists[k]);
        foe.pick = unit_pick(*game_data, res, pet.aura, pet.aura_level, d2d::rules::swing_max_damage(pet.monster.swing_stats(), pet.monster.swing_mode));
        return foe;
    }

// A hurt pet with a regeneration (stat 0x4a), alive after the hit, files its unit event 3 for the next frame
// (FUN_0057c6c0 0x57c8fd..0x57c92f), removing a filed one first (0x57c916): pet_regen.
auto Fight::pet_hurt(Pet& pet, int damage, std::uint32_t now_ms, int hit_class, bool marked, int fraction, bool rolls_get_hit) -> void {
        if ((damage > 0 || fraction > 0 || pet.monster.lifeless) && pet.monster.mode != "DT") {
            (void)hurt(*game_data, pet.monster, damage, now_ms, fraction, hit_class, marked, 0, rolls_get_hit);
            if (pet.monster.alive() && pet.monster.stats.regen > 0) pet.monster.regen_from = now_ms + 40;
            if (pet.monster.alive())
                std::erase_if(pet.buffs, [&](const SelfState& buff) {              // 0x57c93b: its remhit states go
                    const auto* skill = game_data->skills.get(buff.skill);
                    const auto state = skill ? game_data->states.find(skill->aurastate) : game_data->states.end();
                    return state != game_data->states.end() && state->second.remhit;
                });
        }
    }

// Crushing Blow (FUN_005bffc0) sets the life itself (FUN_00627260 on stat 6, at least 0) and files no event:
// no get-hit roll and no regeneration event (pet_regen) of its own; at 0 the record marks the kill (flag 2). Stat 6
// is in 256ths, so the crush keeps the part of a point; under a point left, the record's hit kills (0x57c865).
auto Fight::pet_crushed(Pet& pet, int divisor, int damage_resist, std::uint32_t now_ms) -> void {
        auto& monster = pet.monster;
        if (!monster.alive() || monster.mode == "DT") return;
        const int life = monster.life_fine();
        const int left = int(std::max<std::int64_t>(life - crushing_blow(life, divisor, damage_resist), 0));
        if (left < 256) { monster.hit_points = 0; monster.life_frac = 0; set_mode(*game_data, monster, "DT", now_ms); }
        else monster.set_life_fine(left);
    }

// FUN_0057ac50: on a monster (a pet is one) it first refiles the unit's event 3 for the next frame (pet_regen),
// whatever comes of the poison; then one poison at a time, a new one at least as strong replaces it.
auto Fight::pet_poisoned(Pet& pet, const Foe& foe, std::uint32_t now_ms) -> void {
        auto& monster = pet.monster;
        if (!monster.alive() || foe.poison <= 0 || foe.poison_ticks <= 0) return;
        monster.regen_from = now_ms + 40;
        apply_monster_foe_poison(monster, foe.poison, foe.poison_ticks, now_ms);
    }

auto Fight::pets_cross(const Level* from, const Level* destination, float dx, float dy) -> void {
        for (auto& pet : actor->pets)
            if (pet.where == from && pet.shot_skill < 0 && pet.monster.alive()) {
                pet.where = destination; pet.target = -1; pet.target_hero = -1;
                pet.monster.unit.x -= dx; pet.monster.unit.y -= dy; pet.monster.unit.goal_x -= dx; pet.monster.unit.goal_y -= dy;
                for (auto& [step_x, step_y] : pet.monster.unit.path) { step_x -= dx; step_y -= dy; }
                pet.monster.home_x -= dx; pet.monster.home_y -= dy;
            }
    }

auto Fight::drop_pet(Pet& pet, std::uint32_t now_ms) -> void {
        pet.monster.hit_points = 0;
        pet.monster.life_frac = 0;
        pet.unlisted = true;
        set_mode(*game_data, pet.monster, "DT", now_ms);
    }

// The player's death played out, or an act change in a classic game (FUN_0057fca0, FUN_0053acc0 -> FUN_00575bc0): for
// each PetType row from 1 its list is emptied, every pet of it dying with no killer (FUN_00574570 -> FUN_00574450:
// mode 0), and the hireling's (row 7) one, not dead yet, dies too and waits to be paid for.
auto Fight::pets_die(std::uint32_t now_ms) -> void {
        for (auto& pet : actor->pets) {
            if (!pet.monster.alive() || pet.monster.mode == "DT" || pet.unlisted) continue;
            const auto* skill = game_data->skills.get(pet.skill);
            const auto* type = skill ? game_data->pet_type(skill->pettype) : nullptr;
            if (!type || type == game_data->pet_types.data()) continue;             // no row, or row 0 ("none")
            drop_pet(pet, now_ms);
        }
        if (auto& merc = actor->merc; merc && merc->mode != "DT") {
            merc->hit_points = 0;
            start_dying(*merc);
            merc->mode = "DT"; merc->unit.mode_ms = now_ms; merc->unit.walking = false; merc->unit.path.clear();
            merc->mode_until = now_ms + game_data->npc_timing(merc->npc, "DT").length_ms();
        }
    }

auto Fight::merc_lost() -> void {
        actor->merc.reset();
        actor->character.header.merc_dead = true;
        d2d::log::info("the merc died");
    }

// FUN_00574cc0: on its owner's own subtile, no free spot looked for, its path dropped, and standing it thinks again two
// frames on (FUN_00573780, mode 1's case). A walk has no path left, so it ends and thinks at once (FUN_005a8030).
static void put_on_owner(const GameData& game_data, Monster& pet, float x, float y, std::uint32_t now_ms) {
    pet.unit.x = x; pet.unit.y = y; pet.unit.goal_x = x; pet.unit.goal_y = y;
    pet.unit.walking = false; pet.unit.path.clear();
    pet.home_x = x; pet.home_y = y;
    if (pet.mode == "NU") pet.next_act = now_ms + 2 * 40;
    else if (pet.mode == "WL" || pet.mode == "RN") {
        set_mode(game_data, pet, "NU", now_ms);
        pet.next_act = now_ms;
    }
}

// FUN_005754b0 walks the lists: a pet in none stays where it was.
auto Fight::pets_relocate(const Level* from, const Level* destination, float x, float y, std::uint32_t now_ms) -> void {
        std::erase_if(actor->pets, [&](const Pet& pet) {
            if (pet.unlisted) return false;
            const auto* skill = game_data->skills.get(pet.skill);
            const auto* type = skill ? game_data->pet_type(skill->pettype) : nullptr;
            if (!type || type == game_data->pet_types.data()) return false;          // no row, or row 0 ("none"): not walked
            const auto sub = [](float cells) { return std::int64_t(std::floor(cells * 5)); };
            const std::int64_t off_x = sub(pet.monster.unit.x) - sub(x), off_y = sub(pet.monster.unit.y) - sub(y);
            return d2d::rules::relocated_pet(type->warp, type->range, pet.where == destination, off_x * off_x + off_y * off_y) == d2d::rules::PetMove::drop;
        });
        for (auto& pet : actor->pets) {
            if (pet.where != from || pet.shot_skill >= 0 || !pet.monster.alive() || pet.unlisted) continue;
            pet.where = destination; pet.target = -1; pet.target_hero = -1;
            pet.chase = pet.to_owner = false;
            put_on_owner(*game_data, pet.monster, x, y, now_ms);
        }
        if (actor->merc && actor->merc->mode != "DT") put_on_owner(*game_data, *actor->merc, x, y, now_ms);
    }

auto Fight::pet_aura(Pet& pet, std::uint32_t now_ms) -> void {
        const auto* skill = game_data->skills.get(pet.aura);
        if (!skill || (skill->srvdofunc != ServerDoFunction::kEnemyAura && skill->srvdofunc != ServerDoFunction::kHolyFreeze)
            || pet.aura_level < 1 || now_ms < pet.aura_next || skill->etype < 0 || skill->etype > 4)
            return;
        pet.aura_next = aura_due(*skill, pet.aura_level, now_ms);
        // FUN_005cf3a0 (0x5cf4fa..0x5cf508) and FUN_005d0920 (0x5d0a80..0x5d0a8e):
        // in town, return before FUN_0056e0c0 rolls pet.monster.seed or FUN_0056b7e0 walks.
        if (in_town(level)) return;
        // FUN_005cf3a0 / FUN_005d0920 pass the pet monster unit itself (no player synergies)
        // to FUN_00646ca0 and FUN_0056e0c0 (FUN_00644d50 / FUN_00644e40 / FUN_00644f20).
        const d2d::rules::CalcEnv pet_env{ [](int) { return 0; }, [](int) { return 0; }, [](int) { return 0; }, pet.monster.stats.level, &pet.monster.seed };
        const auto damage = d2d::rules::MissileDamage{ .etype = skill->etype,
                                                   .elo = d2d::rules::elem_damage(game_data->skills, *skill, pet_env, pet.aura_level, false),
                                                   .ehi = d2d::rules::elem_damage(game_data->skills, *skill, pet_env, pet.aura_level, true),
                                                   .elen = d2d::rules::elem_length(game_data->skills, *skill, pet_env, pet.aura_level) };
        // FUN_0056e0c0 rolls once a pulse on pet.monster.seed before FUN_0056b7e0 walks, even when radius <= 0.
        d2d::rules::MissileRoll roll;
        roll.element = d2d::rules::aura_element_roll(damage.elo, damage.ehi, pet.monster.seed);
        const int radius = d2d::rules::eval_calc(game_data->skills, skill->aurarange, pet_env, skill->id, pet.aura_level);
        if (radius <= 0) return;
        const int origin_x = pet.monster.unit.x.subtile(), origin_y = pet.monster.unit.y.subtile();
        for (std::size_t i = 0; i < monsters.size(); ++i) {
            const auto& monster = monsters[i];
            if (monster.type < 0 || std::size_t(monster.type) >= game_data->monsters.types.size()) continue;
            if (skill->srvdofunc == ServerDoFunction::kHolyFreeze) {
                const auto& type_info = game_data->monsters.types[std::size_t(monster.type)];
                if (type_info.diff[std::size_t(std::clamp(monster.difficulty, 0, 2))].cold_effect >= 0) continue;
            }
            if (d2d::rules::area_reach(monster.unit.x.subtile() - origin_x, monster.unit.y.subtile() - origin_y, radius)
                && aura_takes(*skill, monster, pet.monster.unit.x, pet.monster.unit.y, monster.align == 2)) {
                if (monster.align != 2)   // FUN_0057c6c0 0x57c6d5 hostility gate
                    land(i, d2d::rules::missile_blow(damage, target_of(i, true, now_ms), {}, pet.monster.seed, { .hit = true }, &roll), false, now_ms, pet.monster.id);
                if (skill->srvdofunc == ServerDoFunction::kHolyFreeze) monsters[i].shatter = monsters[i].seed.next() % 100 < 20;
            }
        }
        // A player its owner is hostile to: the walk takes a unit of type 0 through the aurafilter (kPlayers,
        // kEnemies: FUN_00554200, player_takes), after the monsters here, and the record lands on them as the
        // pet's (pet_hits_player, no melee event). Holy Freeze's callback (FUN_005d07c0) gates only a monster
        // on its coldeffect; its shatter roll steps a player's seed too (state 0x6b, which d2d reads only at a
        // monster's death, Monster::shatter).
        for (Hero* other : heroes) {
            if (!may_strike(*other)) continue;
            const auto& spot = other->player;
            if (!d2d::rules::area_reach(spot.x.subtile() - origin_x, spot.y.subtile() - origin_y, radius)
                || !player_takes(skill->aura_filter, spot.x, spot.y, false, false, pet.monster.unit.x, pet.monster.unit.y))
                continue;
            pet_hits_player(pet, *other, d2d::rules::missile_blow(damage, player_struck(*other), {}, pet.monster.seed, { .hit = true }, &roll), now_ms, false);
            if (skill->srvdofunc == ServerDoFunction::kHolyFreeze) static_cast<void>(other->seed.next());   // the shatter roll (FUN_005d07c0)
        }
    }

// The Fire Golem's death blast (MonUMod 31 goboom, FUN_005a2840) and a
// trap's (32 firespike_explode, FUN_005a3d20), 4 frames after it dies.

// The Fire Golem's death blast: FUN_005b1cf0 (case BaseId 0x124) gives it
// MonUMod 31 goboom (FUN_005a4850(0x1f, 0)); its hook FUN_005a3800 queues
// FUN_005a2840 (0x5a2840) 4 frames after its death: monstercorpseexplode
// (0x75) on its spot (FUN_0056ecb0) and FUN_0057e090 (radius 6, flags 0x583)
// with a record of 100 physical and 100 fire (0x6400 each, 256ths) on each
// of its owner's enemies within 6 subtiles (dx² + dy² <= 36), the line
// clear of 0x805, through their resistances. True when it blew.
// A trap's is MonUMod 32 firespike_explode, its sumumod (FUN_005c4470):
// FUN_005a3800 queues FUN_005a3d20 4 frames after its death: fire only,
// (El1MinD + rand(El1MaxD - El1MinD) on its seed) << 8, the normal
// columns (+0x10e / +0x120) whatever the difficulty; FUN_0057e090 (flags
// 0, so 0x583) within its level (stat 12) x aip3 (+0x62) subtiles.
// FUN_0057e090 calls FUN_0065a950 and FUN_0065ac70. FUN_0065a6b0 keeps the
// unit's own room when the square of the radius lies inside it; otherwise
// the near list, and FUN_0065a710 lets every room of that list through
// (bugs.md #23). A unit in none of those rooms is missed, however close.
// FUN_0065ac70 walks each room's unit list from its head (room +0x74, next
// at +0xe8). FUN_0064c2c0 inserts at the head, so the hits in a room run
// newest first. monsters is oldest first.
auto Fight::blast_due(const Monster& golem) const -> bool {
        return !golem.alive() && golem.mode == "DT" && !golem.fx_done && golem.type >= 0
            && (game_data->monsters.types[std::size_t(golem.type)].base == game_data->monsters.row("firegolem")
                || std::ranges::contains(golem.mods, d2d::rules::umod::firespike) || std::ranges::contains(golem.mods, d2d::rules::umod::lightningdeath));
    }

auto Fight::golem_blast(Pet& pet, std::uint32_t now_ms) -> bool {
        auto& golem = pet.monster;
        if (!blast_due(golem) || now_ms < golem.unit.mode_ms + 4 * 40) return false;
        golem.fx_done = true;
        if (pet.where != level) return false;
        if (std::ranges::contains(golem.mods, d2d::rules::umod::lightningdeath)) { shadow_nova(pet, now_ms); return true; }
        const auto& type_info = game_data->monsters.types[std::size_t(golem.type)];
        const bool goboom = type_info.base == game_data->monsters.row("firegolem");
        int physical_fine = 0x6400, fire_fine = 0x6400, radius = 6;
        if (!goboom) {
            const auto& normal = type_info.diff[0].elements[0];
            const int spread = normal.max - normal.min;
            physical_fine = 0;
            fire_fine = (normal.min + (spread > 0 ? golem.seed(spread) : 0)) << 8;
            radius = golem.stats.level * type_info.diff[std::size_t(std::clamp(golem.difficulty, 0, 2))].aip[2];
        }
        const int from_x = int(std::floor(golem.unit.x * 5)), from_y = int(std::floor(golem.unit.y * 5));
        const int own = room_of(*level, golem.unit.x, golem.unit.y);
        std::vector<int> rooms;
        if (const auto rect = own >= 0 ? level_room(*level, std::size_t(own)) : std::nullopt;
            rect && rect->x * 5 < from_x - radius && rect->y * 5 < from_y - radius
                && from_x + radius < (rect->x + rect->width) * 5 && from_y + radius < (rect->y + rect->height) * 5)
            rooms.push_back(own);
        else {
            for (const auto& [room_level, near_room] : near_rooms(*game_data, *level, golem.unit.x, golem.unit.y))
                if (room_level == level) rooms.push_back(near_room);
        }
        restamp();                                                   // the lists as they stand now (FUN_0064c2c0 re-files a unit as it changes rooms)
        std::vector<d2d::rules::RoomUnit> units;
        units.reserve(monsters.size());
        for (const auto& other : monsters) {
            const int room = room_of(*level, other.unit.x, other.unit.y);
            units.push_back({ room, std::ranges::contains(rooms, room), other.unit.room_stamp });
        }
        for (const int index : d2d::rules::room_order(units, rooms)) {
            const auto monster_index = std::size_t(index);
            const auto& other = monsters[monster_index];
            const int to_x = int(std::floor(other.unit.x * 5)), to_y = int(std::floor(other.unit.y * 5));
            if (!other.targetable() || d2d::rules::friends(2, other.align) || (to_x - from_x) * (to_x - from_x) + (to_y - from_y) * (to_y - from_y) > radius * radius
                || d2d::rules::sight_blocked(from_x, from_y, 0, to_x, to_y, 0, [&](int at_x, int at_y) { return level->blocked((float(at_x) + 0.5f) / 5, (float(at_y) + 0.5f) / 5, 0x805); }))
                continue;
            const auto target = target_of(monster_index);
            const int physical = d2d::rules::resisted_fine(physical_fine, std::max(target.res[0], -100)), fire = d2d::rules::resisted_fine(fire_fine, target.res[2]);
            d2d::rules::Blow blow{ .hit = true };
            blow.phys = physical_fine >> 8; blow.phys_fine = physical;
            blow.damage = (physical >> 8) + (fire >> 8); blow.frac = (physical & 255) + (fire & 255);
            blow.elemental = fire > 0;
            land(monster_index, blow, false, now_ms, golem.id);
        }
        if (goboom) {
            corpse_guts(golem, now_ms);
            death_look("fireexplosion", golem, now_ms, true);                // FUN_004ad0c0, with row 0x99a's sound
            cues.cue_on(unit_key(kSoundOnMonster, golem.id), "necromancer_corpseexp_1", now_ms, golem.unit.x, golem.unit.y);
        } else death_look("explodingarrowexp", golem, now_ms);               // FUN_004adb20
        d2d::log::info("{} blows up ({} physical, {} fire)", golem.npc.name, physical_fine >> 8, fire_fine >> 8);
        return true;
    }

// A Shadow's (MonUMod 42 lightningdeath, FUN_005a2910), from golem_blast.

// A Shadow's death nova (MonUMod 42, FUN_005a2910 4 frames after its death,
// hook 1 FUN_005a3800): 64 of missile 90 (nova) round it (FUN_0056d400),
// Nova's damage at rules::shadow_nova_level, hitting monsters.
// FUN_0056d400's last argument there, FUN_00663270(90, 0), is the missiles'
// velocity (the maker's params [10], flag 4): the row's at level 0, not the
// nova's own level (the same for 1.14d's row, which has no VelLev).
auto Fight::shadow_nova(Pet& pet, std::uint32_t now_ms) -> void {
        const auto found = game_data->missiles.find("nova");
        const auto* nova = skill_named("Nova");
        if (found == game_data->missiles.end() || !nova) return;
        const auto& missile_info = found->second;
        const auto& shadow = pet.monster;
        const int life_percent = shadow.life_pct();
        const int lvl = d2d::rules::shadow_nova_level(cast_level(0x10c), life_percent);
        const float speed = missile_speed(missile_info, 0);
        const auto ring = std::make_shared<std::vector<int>>();
        for (const auto& [aim_x, aim_y] : d2d::rules::kNovaRing) {
            const float distance = std::max(std::hypot(float(aim_x), float(aim_y)), 0.01f);
            Missile x{ &missile_info, shadow.unit.x, shadow.unit.y, float(aim_x) / distance * speed, float(aim_y) / distance * speed,
                       missile_facing(shadow.unit.x, shadow.unit.y, float(aim_x), float(aim_y)), now_ms, now_ms + std::uint32_t(std::max(missile_info.range, 1)) * 40, {} };
            x.friendly = true; x.caster = actor->id; x.level = lvl; x.skill = nova->id; x.striker = shadow.id; x.struck = ring;
            x.aim_at = offset_target(shadow.unit.x, shadow.unit.y, aim_x, aim_y);   // FUN_0056d400
            seed_made(x);
            pending.push_back(std::move(x));
        }
        d2d::log::info("{} goes up in a nova (level {})", shadow.npc.name, lvl);
    }

// A pet's own swing (FUN_0057b420 on its stats 21 / 22, disassembled 0x57b420..0x57b62b): the range in
// 256ths (no weapon: at least 1 and 2 points, 0x57b499 / 0x57b4b2), stat 111 added to both (none on a
// pet), the low under 1 made 0x100 and a high not above it the low + 0x100 (0x57b4d8..0x57b4f4); one %
// sum, stat 25 (its own damagepercent, summons.cpp, and a curse's: Weaken) floored at -90 (0x57b5a8),
// and each end + MulDiv(end, sum, 100) (stats 18 / 17 add to the low's / high's sum, none on a pet),
// then low + rand(high - low) (0x57b5f7): player_blow's roll on these 256ths,
// on the pet's own seed (+0x20, FUN_0045c3e0), apart from its hit and block rolls.
auto Fight::pet_swing(const Pet& pet) const -> d2d::rules::Fighter {
        const auto swung = pet.monster.classic_stats();
        const int curse = std::max(pet_buff_stat(pet, d2d::d2s::kDamagePercent), -90 - pet.damage_pct);
        // The unscaled A1 through the same classic cut (classic_swing) as the swing's; with none kept,
        // the swing's own (its percent already in it), the curse's alone on top.
        auto unscaled = pet.monster.stats;
        unscaled.a1_min = pet.a1_unscaled[0]; unscaled.a1_max = pet.a1_unscaled[1];
        if (pet.monster.classic) d2d::rules::classic_swing(unscaled, pet.monster.difficulty, pet.monster.row_align);
        const bool own_range = pet.a1_unscaled[1] > 0;
        auto fighter = d2d::rules::simple_fighter(own_range ? unscaled.a1_min : swung.a1_min, own_range ? unscaled.a1_max : swung.a1_max,
                                                  swung.to_hit + swung.to_hit * pet_buff_stat(pet, d2d::d2s::kToHitPercent) / (100 + pet.to_hit_pct));   // stat 119 whole: its own and Enchant's
        int low = fighter.min << 8, high = fighter.max << 8;
        if (low < 1) low = 0x100;
        if (high <= low) high = low + 0x100;
        fighter.phys_lo = low; fighter.phys_hi = high;
        fighter.phys_pct = (own_range ? pet.damage_pct : 0) + curse;
        fighter.monster_crit = pet.monster.stats.crit;
        return fighter;
    }

// A Shadow's blow is its own record (shadow_gear_fighter: its MonEquip gear) with its own
// stat 25 (a curse on it: Weaken) in the same damage % sum before the roll,
// as FUN_0057b420 reads the unit's stat 25 whole: the weapon's, floored at
// -90 (0x57b5a8), and the kick's (FUN_00646280).
// Venom on it (Skills 278: stats 57, 58, 101, pet_buffs): FUN_0057b7d0 rolls
// the unit's whole stats 57 / 58 and, with that roll nonzero, takes a
// positive stat 101 as the length before stat 59 (tools/emu/venom_length.py),
// so the gear's poison runs over Venom's length too, as the player's does.
auto Fight::shadow_fighter(const Pet& pet, d2d::rules::Fighter fighter) -> d2d::rules::Fighter {
        const int percent = pet_buff_stat(pet, d2d::d2s::kDamagePercent);
        fighter.phys_pct = std::max(fighter.phys_pct + percent, -90);
        fighter.kick_pct += percent;
        // Enchant on it: its record rolls the unit's whole stats 48 / 49 (FUN_0057b7d0), as its gear's.
        const std::pair fire{ pet_buff_stat(pet, d2d::d2s::kFireMinDamage), pet_buff_stat(pet, d2d::d2s::kFireMaxDamage) };
        for (auto* pair : { &fighter.elem[0], &fighter.elem_stats[0] }) { pair->first += fire.first; pair->second += fire.second; }
        if (const int length = pet_buff_stat(pet, d2d::d2s::kPoisonOverrideLength); length > 0) {
            const auto total = [&](int rate) { return int(std::int64_t(rate) * length / 256 * (100 + fighter.poison_mastery) / 100); };
            auto& rate = fighter.elem_stats[3];
            rate.first += pet_buff_stat(pet, d2d::d2s::kPoisonMinDamage);
            rate.second += pet_buff_stat(pet, d2d::d2s::kPoisonMaxDamage);
            fighter.elem[3] = { total(rate.first), total(rate.second) };
            fighter.poison_len = length;
            fighter.record_poison_len = length;                         // a missile's record (FUN_0064a930): stat 101 over 0
            fighter.record_poison_count = 0;
        }
        return fighter;
    }

// A Shadow is of the dual classes (FUN_006235a0, class 0x1a2): its kick keeps the wielded weapon's stats as an Assassin's.
auto Fight::shadow_blow_fighter(const Pet& pet, bool kick) const -> d2d::rules::Fighter {
        auto fighter = shadow_fighter(pet, shadow_gear_fighter(pet, false));
        return kick ? kicks_with(std::move(fighter), shadow_fighter(pet, shadow_gear_fighter(pet, true))) : std::move(fighter);
    }

// FUN_0057b7d0 builds a Shadow's blow from its own unit, as any monster's: its MonEquip gear (Pet::gear) at its level
// (stat 12, its owner's: FUN_005d6e70), no strength or dexterity of its own (a monster unit's; its gear's count), its
// MonStats A1 damage none (FUN_005a4f50's 21 / 22: shadowwarrior / shadowmaster 0), so the claw in its hand and the
// gear's flat damage are the swing's (FUN_0057b420), its attack rating stat 19 x stat 119 (combat.md, a monster's).
// The hand that swings is slot 4's weapon, else slot 5's (FUN_0063c9b0); FUN_00623c80 turns the other claw's list
// off (worn_gear's Hands::one). A kick (FUN_00646280) reads no weapon, and its own boots: none in its MonEquip rows. Its to-hit and to-hit % as summon_one made them
// (MonStats A1TH, its skill's aurastat, its gear's) with the hands' weapons other than the swinging one's taken off.
// Its own skills' passives too: FUN_00647280 gives each skill through FUN_00646d60, which has no unit-type test, so a
// passivestate skill on its list (a Master's Claw Mastery, Weapon Block) puts its passivestats at the Shadow's level in
// it (its list's: FUN_006442a0 at 0x646e20), on the passiveitype layer, while its aurastate isn't on. The
// layered masteries count as the player's do (player_fighter): the best that fits its weapon, Weapon Block two claws.
auto Fight::shadow_gear_fighter(const Pet& pet, bool kick) const -> d2d::rules::Fighter {
        using namespace d2d::d2s;
        const auto& monster = pet.monster;
        const Item* swinging = nullptr;
        for (const int slot : { body_location::kRightArm, body_location::kLeftArm })
            for (const auto& item : pet.gear)
                if (!swinging && item.slot == slot)
                    if (const auto info = game_data->rules.item_info.find(item.code); info != game_data->rules.item_info.end() && info->second.kind == 2) swinging = &item;
        const auto all = worn_gear(pet.gear, monster.stats.level);
        const auto gear = worn_gear(pet.gear, monster.stats.level, kick ? Hands::none : Hands::one, swinging);
        auto sum = gear.sum;
        sum[kToHit] += pet.to_hit_unscaled - all.sum[kToHit];
        sum[kToHitPercent] += pet.to_hit_pct + pet_buff_stat(pet, kToHitPercent) - all.sum[kToHitPercent];
        const auto listed_level = [&](int skill) {
            const auto found = std::ranges::find(pet.skill_list, skill, &d2d::rules::ShadowListed::id);
            return found == pet.skill_list.end() ? 0 : found->level;
        };
        const d2d::rules::CalcEnv env{ listed_level, listed_level, [](int) { return 0; }, monster.stats.level, nullptr };
        const auto held = [&](std::string_view state) {
            return std::ranges::any_of(pet.buffs, [&](const SelfState& buff) { const auto* row = game_data->skills.get(buff.skill); return row && row->aurastate == state; });
        };
        const auto type_of = [&](const Item* item) {
            const auto found = item ? game_data->rules.item_info.find(item->code) : game_data->rules.item_info.end();
            return found == game_data->rules.item_info.end() ? std::string{} : found->second.type;
        };
        const auto hand_type = [&](int slot) {
            const auto found = std::ranges::find(pet.gear, slot, &Item::slot);
            return type_of(found == pet.gear.end() ? nullptr : &*found);
        };
        const auto is_type = [&](const std::string& type, const std::string& want) { return !type.empty() && d2d::rules::type_is(game_data->rules, type, want); };
        const bool two_claws = is_type(hand_type(body_location::kRightArm), "h2h") && is_type(hand_type(body_location::kLeftArm), "h2h");
        std::array<std::int64_t, 4> best{};                                // 342, 343, 344, 348
        for (const auto& passive : d2d::rules::passive_stats(game_data->skills, env, held)) {
            if (passive.stat < 0 || std::size_t(passive.stat) >= sum.size()) continue;
            if (passive.itype.empty()) { sum[std::size_t(passive.stat)] += passive.value; continue; }
            const std::size_t mastery = passive.stat >= kPassiveMasteryMeleeToHit && passive.stat <= kPassiveMasteryMeleeToHit + 2
                                            ? std::size_t(passive.stat - kPassiveMasteryMeleeToHit) : passive.stat == kPassiveWeaponBlock ? 3 : 4;
            if (mastery == 4) continue;
            const bool fits = mastery < 3 ? is_type(type_of(gear.weapon), passive.itype)
                                          : two_claws && (is_type(hand_type(body_location::kRightArm), passive.itype) || is_type(hand_type(body_location::kLeftArm), passive.itype));
            if (fits) best[mastery] = std::max<std::int64_t>(best[mastery], passive.value);
        }
        for (std::size_t k = 0; k < 3; ++k) sum[kPassiveMasteryMeleeToHit + k] += best[k];
        sum[kPassiveWeaponBlock] += best[3];
        Stats stats;
        stats.values[kLevel] = monster.stats.level;
        d2d::rules::ClassGains gains;
        gains.to_hit = 35;                                                // make_fighter's (dex - 7) x 5: a monster's dex x 5
        const auto boots = std::ranges::find(pet.gear, body_location::kFeet, &Item::slot);
        return d2d::rules::make_fighter(game_data->rules, gear.weapon, nullptr, sum, gear.weapon_sum, stats, gains, monster.stats.armor_class, pet.res,
                                        boots == pet.gear.end() ? nullptr : &*boots);
    }

// A SkillDamage pet's swing damage and to-hit at its owner's level in the
// summoning skill now (FUN_0056e000: FUN_00644aa0, FUN_00647bc0 /
// FUN_00647d00 >> 8, FUN_006449f0), run each frame before it acts.
auto Fight::pet_skill_damage(Pet& pet) -> void {
        const auto* skill = pet.skill_damage && skill_level ? game_data->skills.get(pet.skill) : nullptr;
        if (!skill) return;
        const int lvl = skill_level(skill->id);
        const auto env = calc_env();
        const int low = d2d::rules::skill_phys(game_data->skills, *skill, env, lvl, false) >> 8;
        const int high = std::max(d2d::rules::skill_phys(game_data->skills, *skill, env, lvl, true) >> 8, low);
        const int to_hit = d2d::rules::skill_tohit(game_data->skills, *skill, env, lvl);
        const int more_low = low - pet.skill_low, more_high = high - pet.skill_high, more_to_hit = to_hit - pet.skill_to_hit;
        if (more_low == 0 && more_high == 0 && more_to_hit == 0) return;
        auto& stats = pet.monster.stats;
        pet.a1_unscaled[0] += more_low; pet.a1_unscaled[1] += more_high;
        stats.a1_min = pet.a1_unscaled[0] + pet.a1_unscaled[0] * pet.damage_pct / 100;
        stats.a1_max = pet.a1_unscaled[1] + pet.a1_unscaled[1] * pet.damage_pct / 100;
        stats.a2_min += more_low; stats.a2_max += more_high;
        stats.s1_min += more_low; stats.s1_max += more_high;
        pet.to_hit_unscaled += more_to_hit;
        stats.to_hit = pet.to_hit_unscaled + pet.to_hit_unscaled * pet.to_hit_pct / 100;
        stats.to_hit2 += more_to_hit; stats.to_hit_s1 += more_to_hit;
        pet.skill_low = low; pet.skill_high = high; pet.skill_to_hit = to_hit;
    }

// The pets' turn, the merc's way: each goes for the nearest monster
// within 8 of the player that has noticed them (or within 4 of the
// pet), strikes it in reach on its A1's action frame (its damage and
// attack rating against the monster's defense), and otherwise follows
// the player. A dead one plays its death and is gone.
// The traced AIs (rules::traced_pet_ai) run their own thinks instead.

// Of the 1.14d player summons only a revived monster reaches this
// think (its own MonStats AI): every other summon's AI is traced, and
// Decoy's (Idle, 0x5b0cd0) and Bone Wall's / Prison's (BoneWall,
// FUN_005e0400) only stand (pet.idle).
auto Fight::pets_regen(std::uint32_t now_ms) -> void {
        for (auto& pet : actor->pets)   // the pet's own room (FUN_00620bb0 on the unit, FUN_0061ab00): one left behind keeps its level's
            pet_regen(*game_data, pet.monster, !pet.where || d2d::rules::level_ids::is_town(pet.where->id), now_ms);
    }

// `regen`: each pet's regeneration now (in town, where nothing strikes it); else the caller's, after the missiles.
auto Fight::pets_turn(std::uint32_t now_ms, float elapsed, const Crowd& crowd, bool regen) -> void {
        for (auto& pet : actor->pets) (void)golem_blast(pet, now_ms);
        // A pet whose time is up dies now (mode 0), so a Bone Prison piece's partydead takes the rest this frame.
        for (auto& pet : actor->pets)
            if (pet.until && now_ms >= pet.until && pet.monster.alive()) {
                if (pet.killself && pet.monster.uninterruptable()) { pet.until = now_ms + 3 * 40; continue; }   // killself's retry, below
                pet.monster.hit_points = 0;
                set_mode(*game_data, pet.monster, "DT", now_ms);
            }
        prison_falls(actor->pets, *game_data, now_ms);
        // FUN_0057d9b0 rolls to-hit on whatever unit pointer it's given, dead or not (no mode
        // test): a pet's corpse keeps its own seed in game.exe past this point, so an in-flight
        // missile it owns must keep one too, once the pet itself is about to go (missile_flight.hpp
        // "an owner d2d has dropped").
        std::erase_if(actor->pets, [&](const Pet& pet) {
            if (pet.monster.alive() || pet.monster.mode != "DT" || now_ms < pet.monster.mode_until || blast_due(pet.monster)) return false;
            std::shared_ptr<d2d::rules::Rng> retained;   // one seed per pet: its missiles share the roll sequence a single unit would give
            for (auto& missile : missiles)
                // A revived pet's shot keys its owner-lookup on Missile::owner (missile_flight.hpp); a
                // Shadow's bow Attack (fire, launch) on Missile::striker (Fight::owner_seed) instead.
                if ((missile.owner == pet.monster.id || missile.striker == pet.monster.id) && !missile.owner_unit_seed) {
                    if (!retained) retained = std::make_shared<d2d::rules::Rng>(pet.monster.seed);
                    missile.owner_unit_seed = retained;
                }
            return true;
        });
        for (const auto& made : std::exchange(actor->pet_summons, {}))            // a Shadow's traps and Blade Sentinel from last turn
            if (const auto* skill = game_data->skills.get(made.skill)) {
                if (skill->srvdofunc == ServerDoFunction::kBladeSentinel) blade_sentinel(*skill, made.level, made.from_x, made.from_y, made.x, made.y, made.caster_level, now_ms);
                else summon(*skill, made.level, made.x, made.y, now_ms);
            }
        if (regen) pets_regen(now_ms);
        std::vector<Monster> born;                                         // what the revived ones' thinks make (a nest's young)
        for (auto& pet : actor->pets) {
            auto& monster = pet.monster;
            auto& unit = monster.unit;
            const bool curse_spent = pet.curse.skill >= 0 && now_ms >= pet.curse.until;
            if (curse_spent) pet.curse = {};
            if (std::erase_if(pet.buffs, [&](const SelfState& buff) { return now_ms >= buff.until; }) > 0 || curse_spent) pet_buffs(pet);
            pet_holy_freeze_end(pet, now_ms);
            pet_speeds(pet);
            if (!monster.alive() || pet.where != level || monster.type < 0 || std::size_t(monster.type) >= game_data->monsters.types.size()) continue;
            unit.turns_on = true;                                        // a monster unit's turn, a step a frame (turn_frame)
            if (!unit.walking) turn_frame(unit);
            const auto& ai_name = game_data->monsters.types[std::size_t(monster.type)].ai_name;
            const bool traced = d2d::rules::traced_pet_ai(ai_name);
            const bool revived = !traced && ai_name != "NecroPet";       // a revived monster: its own think runs its modes (monster_update)
            if (!revived) pet_breath(pet, now_ms);                         // a revived one's breath is its update's (breathe), below
            pet_skill_damage(pet);                                          // its swings at the owner's level now
            for (const auto& buff : pet.buffs)                              // a Shadow's Blade Shield, as the player's
                if (const auto* skill = game_data->skills.get(buff.skill); skill && skill->srvdofunc == ServerDoFunction::kBladeShield && now_ms >= pet.blade_next) {
                    pet.blade_next = now_ms + std::uint32_t(std::max(calc(*skill, skill->perdelay_calc, buff.level), 1)) * 40;
                    blade_shield(*skill, buff.level, unit.x, unit.y, shadow_fighter(pet, shadow_gear_fighter(pet, false)), false, monster.id, monster.seed, now_ms);
                }
            if (pet.until && now_ms >= pet.until) {
                // A killself end (Revive's, an item's reanimate) is its event 7 under MonUMod 21 (FUN_005a3aa0): in
                // state 0x36 it comes again 3 frames on; else its owner drops it (FUN_005750e0(id, 1) -> FUN_00574450:
                // mode 0).
                if (pet.killself && monster.uninterruptable()) pet.until = now_ms + 3 * 40;
                else { monster.hit_points = 0; set_mode(*game_data, monster, "DT", now_ms); continue; }
            }
            if (monster.mode == "KB") { if (d2d::game::knock_slide(monster, now_ms)) continue; set_mode(*game_data, monster, "GH", now_ms); }   // knocked back, then its get-hit
            // An Inferno Sentry's breath holds its skill's mode (FUN_005cc240 / do 95), and a monster thinks only once
            // its mode ends: no shot is spent before the breath is over. A revived monster's goes on in its update
            // (monster_update's breathe), which holds its think and owner step the same way (due, below).
            if (monster.breath >= 0 && !revived) continue;
            if (pet.aura >= 0) pet_aura(pet, now_ms);
            if (pet.idle) continue;                            // Decoy stands where it was cast
            if (pet.seq && (monster.mode == "GH" || monster.mode == "KB" || monster.mode == "DT")) pet.seq = nullptr;   // struck: the sequence is cut
            if (pet.seq) {
                // Dragon Flight's do (FUN_005d7850) on each event of its sequence, by the row it is read
                // on (unit +0x38 >> 8, rules::seq_step_row): odd kicks, even flies, as the player's.
                const auto ticks = std::int64_t((now_ms - unit.mode_ms) / 40);
                const int reached = int(std::min<std::int64_t>(ticks * pet.seq_rate / 256, std::int64_t(pet.seq->size()) - 1));
                for (; pet.seq_done <= reached; ++pet.seq_done)
                    if ((*pet.seq)[std::size_t(pet.seq_done)].event == 1) {
                        unit.cast_light = 0;
                        shadow_cast(pet, now_ms, crowd, d2d::rules::seq_step_row(pet.seq_done, pet.seq_rate) % 2 ? 2 : 1);
                    }
                if (now_ms < monster.mode_until) continue;
                pet.seq = nullptr;
                pet.cast = -1;
                set_mode(*game_data, monster, "NU", now_ms);
            }
            if (!revived && monster.mode != "NU" && monster.mode != "WL" && monster.mode != "RN" && monster.mode != "GH" && monster.mode != "DT") {
                const bool action_due = mode_has_action(*game_data, monster, monster.mode) && now_ms >= unit.mode_ms + action_due_ms(*game_data, monster, monster.mode);   // FUN_005539b0's tick at its mode rate
                if (action_due && pet.cast >= 0) unit.cast_light = 0;
                if (!monster.struck && (pet.target >= 0 || pet.target_hero >= 0 || pet.cast >= 0) && action_due) {
                    monster.struck = true;
                    const auto monster_index = std::size_t(std::max(pet.target, 0));
                    Hero* const struck_player = pet.target_hero >= 0 ? hero_of(pet.target_hero) : nullptr;
                    if (pet.cast >= 0) {
                        pet_cast(pet, now_ms, crowd);
                    } else if (pet.target_hero >= 0) {
                        // At a hostile player: its shot as at a monster, or its swing on their defence (pet_hits_player).
                        if (struck_player && may_strike(*struck_player)) pet_attack_player(pet, *struck_player, now_ms);
                    } else if (const auto* missile_info = pet.ranged >= 0 ? pet_missile(*game_data->skills.get(pet.ranged), pet.variant) : nullptr; missile_info && monsters[monster_index].alive()) {
                        pet_shoot(pet, *missile_info, monsters[monster_index].unit.x, monsters[monster_index].unit.y, now_ms);
                    } else if (monsters[monster_index].targetable() && blow_reaches(*game_data, level, monster, monsters[monster_index].unit, monsters[monster_index].type)) {
                        auto target = target_of(monster_index);
                        // A Shadow swings its own gear's blow (shadow_gear_fighter); its skills are shadow_cast's. Its rolls are on its own
                        // unit seed (FUN_0057d9b0, FUN_0057b420 take the swinging unit's, the pet's and a Shadow's alike), the block
                        // on the struck one's.
                        auto& struck_seed = monsters[monster_index].seed;
                        auto blow = pet.mirror ? d2d::rules::player_blow(shadow_fighter(pet, shadow_gear_fighter(pet, false)), target, monster.stats.level, monster.seed, {}, nullptr, &struck_seed)
                                               : d2d::rules::player_blow(pet_swing(pet), target, monster.stats.level, monster.seed, {}, nullptr, &struck_seed);
                        add_pet_fire(pet, blow, target.res[2]);
                        pet_strike(pet, monster_index, blow, now_ms);
                    }
                }
                if (now_ms < monster.mode_until) continue;
                pet.cast = -1;
                set_mode(*game_data, monster, "NU", now_ms);
            }
            if (!revived && monster.mode == "GH" && now_ms < monster.mode_until) continue;
            if (!revived && monster.mode == "GH") {   // its end (FUN_005a8030) goes to NU, whose start (FUN_005a73e0) files the think aidel on
                set_mode(*game_data, monster, "NU", now_ms);
                if (monster.next_act <= now_ms) {
                    const int aidel = game_data->monsters.types[std::size_t(monster.type)].diff[std::size_t(monster.difficulty)].aidel;
                    monster.next_act = now_ms + std::uint32_t(now_ms < monster.stunned_until ? 0x2d : aidel > 0 ? aidel : 15) * 40;
                }
            }
            if (ai_name == "NecroPet") { necropet_turn(pet, now_ms, elapsed, crowd); continue; }
            if (traced) { pet_think_turn(pet, now_ms, elapsed, crowd); continue; }
            // A pet on a monster AI gets here: a summon whose MonStats AI isn't a pet AI (do 119,
            // FUN_005c7390, asks FUN_0056d940 for no special AI, request +0xc 0, so FUN_005b15d0 takes
            // its MonStats AI row, +0x1e), or a revived monster (Revive, do 58). game.exe raises
            // the corpse itself (FUN_005c56c0: FUN_00553540 is the unit cast
            // at) on its own MonStats think: FUN_005c55c0 sets its owner
            // (FUN_0058f030) and its next think, and swaps no AI (no
            // FUN_005b0e00).
            // Its AI driver's first step (FUN_005b0ff0) has its owner (FUN_005c55c0 sets AI control +0xc / +0x10 to
            // the player, 0x5c561b): rules::leader_follow with a player leader, before anything else. Over 0x14
            // (its own size off) a walk to a spot 0x13 about the owner (FUN_005df530); within 1 a back-off 0x13
            // (FUN_005defe0), failing that the walk; the owner dead, never again.
            // Past that step it searches as its monster (below).
            {
                const auto& kind = game_data->monsters.types[std::size_t(monster.type)];
                const auto sub = [](float cells) { return int(std::floor(cells * 5)); };
                const int own_x = sub(unit.x), own_y = sub(unit.y), owner_x = sub(actor->player.x), owner_y = sub(actor->player.y);
                const int gap = d2d::rules::near_distance(owner_x - own_x, owner_y - own_y, kind.size);
                // Its walk %: 75 (FUN_00573cb0) + stat 0x43 on all its lists (FUN_00623f50, 0x624140: FUN_00625480), its
                // buffs' and a boss's Holy Freeze list's too; monster_update's past the step.
                monster.walk_pct = std::max(kMonsterVelocityPct + pet.speed_pct + pet_buff_stat(pet, d2d::d2s::kVelocityPercent), 25);
                const auto walk_speed = cells_per_sec(float(kind.velocity)) * float(monster.walk_pct) / 100;
                const int stride = int(std::lround(walk_speed * elapsed * 5 * 4096));
                const int aidel = kind.diff[std::size_t(monster.difficulty)].aidel;
                const auto walk_ends = [&] {                  // NU: FUN_005a73e0 files its think AIDel frames on (0: 15)
                    set_mode(*game_data, monster, "NU", now_ms);
                    if (!monster.think_pending() || monster.next_act <= now_ms) monster.next_act = now_ms + std::uint32_t(aidel > 0 ? aidel : 15) * 40;
                };
                if (pet.homing && !unit.path.empty()) {       // the walk the step set going: on to its end
                    if (!walk_on(*level, unit, stride, crowd)) { pet.homing = false; walk_ends(); }
                    else if (monster.mode != "WL") set_mode(*game_data, monster, "WL", now_ms);
                    continue;
                }
                pet.homing = false;
                // The step is its think's first (FUN_005b1740 -> FUN_005b10e0): it runs when a think is due.
                const bool due = monster.think_pending() && now_ms >= monster.next_act && !monster.uninterruptable() && now_ms >= monster.frozen_until
                                 && now_ms >= monster.stunned_until    // stunned, FUN_005b10e0 stands it 3 first (monster_update)
                                 && monster.breath < 0;                 // a breath holds its mode: no think till it ends (breathe)
                bool backed = false;
                if (due && !monster.leader_lost && kind.can_walk && !dead() && gap <= 1) {   // FUN_005defe0: 0x13 off on each axis, away
                    const int away_x = own_x < owner_x ? -1 : owner_x < own_x ? 1 : 0, away_y = own_y < owner_y ? -1 : owner_y < own_y ? 1 : 0;
                    backed = set_off(*level, unit, (float(own_x + 0x13 * away_x) + 0.5f) / 5, (float(own_y + 0x13 * away_y) + 0.5f) / 5, false, crowd);
                }
                if (due) {
                    const auto step = d2d::rules::leader_follow(monster.leader_lost ? -1 : 0, 0, kind.can_walk, true, dead(), gap, backed);
                    if (step.cleared) monster.leader_lost = true;
                    if (step.walk) {
                        const auto [spot_x, spot_y] = d2d::rules::spot_about(monster.seed, owner_x, owner_y, 0x13);
                        set_off(*level, unit, (float(spot_x) + 0.5f) / 5, (float(spot_y) + 0.5f) / 5, false, crowd);
                    }
                    if (step.acted) {
                        pet.target = -1;
                        monster.thought_ms = now_ms;              // this think spent on the step
                        pet.homing = !unit.path.empty() && walk_on(*level, unit, stride, crowd);
                        if (pet.homing) { if (monster.mode != "WL") set_mode(*game_data, monster, "WL", now_ms); }
                        else walk_ends();
                        continue;
                    }
                }
            }
            if (pet.target >= 0 && !monsters[std::size_t(pet.target)].alive()) pet.target = -1;
            // Its search is its monster's (FUN_005dd7f0): alignment 2 (FUN_005c55c0's FUN_005543b0), so
            // FUN_005dd0b0 mode 5 over the monsters about it, the player's side its friends; a revived one keeps
            // its corpse's sighted flag (8: no sight test once it has found one). Its think does it (below), on
            // each think, a target or not. One that can't walk (Velocity 0) searches here when it has no target
            // and times its shots by its own clock.
            const auto& type_info = game_data->monsters.types[std::size_t(monster.type)];
            const bool standing = type_info.velocity <= 0;
            if (standing && pet.target < 0) {
                restamp();                                    // the room lists as they stand now
                std::vector<Foe> foes;
                foes.reserve(monsters.size());
                for (auto& other : monsters) {
                    const auto& other_type = game_data->monsters.types[std::size_t(other.type)];
                    Foe& foe = foes.emplace_back();
                    foe.x = other.unit.x; foe.y = other.unit.y; foe.level = other.stats.level;
                    foe.alive = other.targetable() && other.mode != "DT";
                    foe.size = other_type.size; foe.threat = other_type.threat; foe.monster = &other; foe.id = other.id; foe.room_stamp = other.unit.room_stamp;
                    foe.seed = &other.seed;
                }
                pet.target = search_foe(*game_data, *level, monster, foes, crowd);
            }
            if (standing) {                                  // a Hydra: it stands and shoots what comes in range
                if (pet.target >= 0 && std::hypot(monsters[std::size_t(pet.target)].unit.x - unit.x, monsters[std::size_t(pet.target)].unit.y - unit.y) > 6.f) pet.target = -1;
                for (std::size_t i = 0; pet.target < 0 && i < monsters.size(); ++i)
                    if (monsters[i].targetable() && std::hypot(monsters[i].unit.x - unit.x, monsters[i].unit.y - unit.y) <= 6.f) pet.target = int(i);
                if (pet.target >= 0 && now_ms >= monster.next_act) {
                    const auto& target = monsters[std::size_t(pet.target)];
                    turn_to(unit, target.unit.x.subtile(), target.unit.y.subtile());   // a monster unit's turn (FUN_006485f0)
                    set_mode(*game_data, monster, game_data->npc_timing(monster.npc, "A1").directions ? "A1" : "NU", now_ms);
                    monster.struck = false;
                    monster.next_act = now_ms + std::uint32_t(std::max(game_data->monsters.types[std::size_t(monster.type)].diff[std::size_t(monster.difficulty)].aidel, 15)) * 40;
                }
                continue;
            }
            // Past its owner step, its own MonStats think (FUN_005c55c0 swaps no AI): the monster's update, as a
            // converted monster's, over the monsters as foes (its search mode 5 there, its pick its target); the
            // blows it lands go on them, a kill its owner's (FUN_0057e7b0). With no monster about (a town, a
            // cleared level) its think runs all the same and its search finds none: its AI's missed search (a
            // stand, a wander) as on a level where every foe is dead. monster_update wants a foe to hold, so it
            // gets one dead and out of reach there.
            // Its update has the level's doors, its spawn area's seen flags and the rooms in play (a door
            // opened at a think, a teleport's spot). What its think makes (a nest's young, FUN_005b2a00) takes
            // its own MonStats Align (FUN_005543b0 there), not its maker's: a plain monster of the level, added
            // once the pets have run. Its group is its owner (FUN_0058f030 at FUN_005c55c0's
            // d2d_ai_minion_attach): the owner step above, its pack leader none (-1). In a town too: FUN_005b2a00
            // makes them there (no town test), into the town's own list (Fight::enter).
            restamp();                                                  // the room lists as they stand now
            std::vector<Foe> foes;
            foes.reserve(monsters.size() + 1);
            for (auto& other : monsters) foes.push_back(monster_foe(other, now_ms));
            // A player its owner is hostile to is its foe too, after the monsters: its search's enemy test
            // (FUN_005dca70 -> FUN_00554200) takes the pet to its owner, and two players are enemies by the
            // owner's relation bit 8 (may_strike). What it lands goes to that player's frame (Hero::pet_hits).
            std::vector<Hero*> struck_players;
            Hero* const owner = actor;
            for (Hero* other : heroes) {
                if (!may_strike(*other)) continue;
                act_as(*other);
                foes.push_back(player_foe(now_ms));
                act_as(*owner);
                foes.back().hostile = true;
                struck_players.push_back(other);
            }
            if (foes.empty()) {
                Foe& none = foes.emplace_back();
                none.alive = false;
                none.x = float(unit.x) + kNoFoeOff; none.y = float(unit.y) + kNoFoeOff;
            }
            monster.leader = -1;                                        // its leader is its owner (the step above), no pack
            // Its velocitypercent (Revive's, its buffs') and a curse's damage % on it as a monster's own (the walk %,
            // the swing); its damagepercent and to-hit % are in its stats already (summon_one).
            monster.speed_pct = pet.speed_pct + pet_buff_stat(pet, d2d::d2s::kVelocityPercent);
            monster.dmg_pct = std::max(pet_buff_stat(pet, d2d::d2s::kDamagePercent), -90);
            monster.given_to_hit = pet_buff_stat(pet, d2d::d2s::kToHitPercent);
            monster.given_fire = { pet_buff_stat(pet, d2d::d2s::kFireMinDamage), pet_buff_stat(pet, d2d::d2s::kFireMaxDamage) };
            const int from_x = monster.unit.x.subtile(), from_y = monster.unit.y.subtile();
            (void)monster_update(*game_data, *level, monster, foes, rng, now_ms, elapsed, crowd, missiles, monsters, &born, &area_seen, &open_door,
                                 &spawning.levels[level], game_players(), &spawning);
            spider_lays(*game_data, monster, from_x, from_y, now_ms, missiles);
            monster_shows(monster, now_ms);
            if (const auto* started = game_data->skills.get(std::exchange(monster.skill_sound, -1))) {   // FUN_004c6140, as Fight::monster_sounds
                start_cast_overlay(*started, false, monster.one_shots, now_ms);
                light_monster_cast(monster, *started);
            }
            pet.target = monster.searched >= 0 && std::size_t(monster.searched) < monsters.size() ? monster.searched : -1;   // its think's search pick, a monster
            for (std::size_t i = 0; i < monsters.size(); ++i)
                if (!foes[i].blows.empty() || !foes[i].crushed.empty() || foes[i].knocked_from) land_on_monster(i, foes[i], now_ms, true);
            for (std::size_t k = 0; k < struck_players.size(); ++k)
                if (auto& struck = foes[monsters.size() + k]; struck.hits > 0 || struck.soft_hits > 0 || struck.blocked || struck.knocked_from)
                    struck_players[k]->pet_hits.push_back(std::move(struck));
        }
        // Each pet's animation rate as the client draws it (UnitState::rate_pct, the view's play_rate). game.exe's
        // client rates a monster unit with FUN_00623f50 at each mode's start (FUN_00624390's type-1 arm, 0x6244de)
        // and, on a move command (S->C 0x67 / 0x68: the host unit's stat 0x43, FUN_0053b910 / FUN_0053b7f0), first
        // takes that walk % as its own (FUN_004aff60, 0x4b0d42..0x4b0d7a); its frame step adds the rate each frame
        // (FUN_004bcbb0, 0x4bcda1). Only a player look sets a pet apart (below). A walk's % is pet_walking's (a
        // revived monster's, monster_update's or its walk back's above); the client keeps the last one through the
        // other modes. A player look (FUN_00645270) changes only a walk's or run's base: its NU, A1, A2 and SC rate
        // as the plain monster's (tools/emu/pet_anim_rates.py player-modes).
        for (auto& pet : actor->pets) {
            auto& monster = pet.monster;
            if (const auto cls = player_look(*game_data, pet); cls && (monster.mode == "WL" || monster.mode == "RN")) {
                // FUN_00645270 in FUN_00623f50 selects the player bases (FUN_006213d0).
                const bool run = monster.mode == "RN";
                const int bonus = run ? d2d::rules::run_percent(game_data->walk_velocity[*cls], game_data->run_velocity[*cls]) : 0;
                const int rate = d2d::rules::moving_anim_rate(run, pet_walk_pct(pet, bonus));
                const auto& timing = game_data->npc_timing(monster.npc, monster.mode);
                const int speed = int(timing.speed ? timing.speed : timing.cof_speed ? timing.cof_speed : 256);
                monster.unit.rate_pct = int((std::int64_t(rate) * 100 + speed - 1) / speed) - 100;
                continue;
            }
            if (monster.type < 0 || std::size_t(monster.type) >= game_data->monsters.types.size()) continue;
            const auto& ai_name = game_data->monsters.types[std::size_t(monster.type)].ai_name;
            const bool revived = !d2d::rules::traced_pet_ai(ai_name) && ai_name != "NecroPet";
            if (!revived && (monster.mode == "WL" || monster.mode == "RN")) monster.walk_pct = pet_walk_pct(pet, 0);
            monster.unit.rate_pct = anim_rate_pct(*game_data, monster, monster.mode);
        }
        std::vector<int> born_ids;                                         // as the monsters' own (Fight::world): a minion's owner by its place
        for (auto& young : born) {
            if (young.owner_born >= 0 && std::size_t(young.owner_born) < born_ids.size()) young.party_owner = born_ids[std::size_t(young.owner_born)];
            add_monster(std::move(young));
            born_ids.push_back(spawning.next_monster_id - 1);
        }
    }

// A pet's walk between thinks (a walk at its target ends in reach); true
// while it walks or isn't due a think.
auto Fight::pet_walking(Pet& pet, std::uint32_t now_ms, float /* elapsed: a turn is a frame */, const Crowd& crowd) -> bool {
        auto& monster = pet.monster;
        auto& unit = monster.unit;
        const auto& type_info = game_data->monsters.types[std::size_t(monster.type)];
        if (pet.target >= 0 && (std::size_t(pet.target) >= monsters.size() || !monsters[std::size_t(pet.target)].alive())) { pet.target = -1; pet.chase = false; }
        if (const Hero* hero = pet.target_hero >= 0 ? hero_of(pet.target_hero) : nullptr; pet.target_hero >= 0 && (!hero || !may_strike(*hero))) {
            pet.target_hero = -1; pet.chase = false;                  // gone, dead, or no longer hostile
        }
        int foe_size = 0;
        const UnitState* foe_at = pet_foe_unit(pet, foe_size);
        // A walk at its foe ends where its think would call the foe in melee (think_melee), so a foe behind a wall
        // isn't a chase the walk stops at once and the think sets off again. ponytail: game.exe's own end of a
        // pet's walk at a unit isn't traced; no function of its mode or path update asks FUN_00622c40.
        const auto in_melee = [&](const UnitState& foe) {
            return think_melee(*game_data, level, monster, foe, pet.target_hero >= 0 ? -1 : monsters[std::size_t(pet.target)].type);
        };
        if (unit.walking) {
            if (pet.chase && (!foe_at || in_melee(*foe_at))) {
                unit.walking = false; unit.path.clear();
            } else {
                // MonStats Velocity in WL and RN (FUN_00621360, +0x32) x the walk % (FUN_00623f50).
                int velocity = type_info.velocity, run_pct = 0;
                // In a state that looks like a player class (States gfxtype 2:
                // the Shadows' "shadowwarrior", class 6) it moves as that class
                // (FUN_00645270 -> FUN_00621360: CharStats WalkVelocity, +0x40, in
                // any mode); a Shadow's MonStats Velocity is 0. Its RN takes the
                // player's run list as a player's does (FUN_00624390 ->
                // FUN_00620e80): velocitypercent + RunVelocity x 100 / WalkVelocity - 100.
                if (const auto* summoning = game_data->skills.get(pet.skill); summoning && !summoning->aurastate.empty())
                    if (const auto state = game_data->states.find(summoning->aurastate); state != game_data->states.end() && state->second.gfx_type == 2) {
                        const auto cls = std::size_t(std::clamp(state->second.gfx_class, 0, 6));
                        velocity = game_data->walk_velocity[cls];
                        if (monster.mode == "RN") run_pct = d2d::rules::run_percent(game_data->walk_velocity[cls], game_data->run_velocity[cls]);
                    }
                const UnitState* walk_at = pet.to_owner ? &actor->player : pet.chase ? foe_at : nullptr;
                if (walk_on(*level, unit, path_velocity(velocity, pet_walk_pct(pet, run_pct)), crowd, walk_at)) return true;
            }
            pet.chase = pet.to_owner = false;
            set_mode(*game_data, monster, "NU", now_ms);
            monster.next_act = now_ms;                                    // a walk's end thinks at once (FUN_005a8030)
        }
        return monster.mode != "NU" || now_ms < monster.next_act;
    }

// The owner's other pets, the merc among them, within 2 of this one
// (FUN_00574de0 with FUN_005e3900): a think's mode 4 crowd.

// FUN_00574de0 walks the owner's pet list (player data +0x44), every
// PetType row from 1, and FUN_005e3900 counts each unit but this pet with
// FUN_005dc380 (merc_gap from this pet's size) under 2. The merc is in it:
// FUN_00573270 binds a hireling with FUN_00575e90(merc, 7, ..), PetType 7
// "hireable". Only the count above 0 is read (FUN_005e3930 / FUN_005e3ea0
// mode 4); the unit FUN_005e3900 keeps (+4) isn't, so the order doesn't
// matter.
// A dead one doesn't count: at its death (FUN_0057ccb0) a player's pet
// leaves the list (FUN_005751a0 -> FUN_005750e0), and the merc's node
// (row 7) is flagged bit 0, which FUN_00574de0 skips until it's raised.
auto Fight::pet_crowd(const Pet& pet) const -> int {
        auto sub = [](float cells) { return int(std::floor(cells * 5)); };
        const auto& unit = pet.monster.unit;
        const int pet_x = sub(unit.x), pet_y = sub(unit.y);
        const int size = std::max(game_data->monsters.types[std::size_t(pet.monster.type)].size, 1);
        const auto close_by = [&](const UnitState& other) { return d2d::rules::merc_gap(pet_x, pet_y, size, sub(other.x), sub(other.y)) < 2; };
        int crowd = int(std::ranges::count_if(actor->pets, [&](const Pet& other) {
            return &other != &pet && other.monster.alive() && other.where == level && close_by(other.monster.unit);
        }));
        if (actor->merc && actor->merc->alive() && close_by(actor->merc->unit)) ++crowd;
        return crowd;
}

// FUN_005dd0b0 mode 5 over the near rooms' units (its enemy test FUN_005dca70 -> FUN_00554200): the
// monsters, and each player the owner is hostile to, as a revived pet's (pets_turn): FUN_00554200 takes the
// pet to its owner, two players enemies by the owner's relation bit 8 (may_strike). A player is size 2
// (FUN_00620510) and threat 14 (FUN_005dc920); players sit in the rooms' lists with the monsters, so
// `ordered` takes them all in those lists' order (room_order), as a monster's own search does.
auto Fight::pet_nears(const Monster& searcher, int size, bool need_sight, bool ordered) -> PetNears {
        const auto sub = [](float cells) { return int(std::floor(cells * 5)); };
        const auto centre = [](int subtile) { return (float(subtile) + 0.5f) / 5; };
        const bool town = d2d::rules::level_ids::is_town(level->id);
        const int pet_x = sub(searcher.unit.x), pet_y = sub(searcher.unit.y);
        const auto wall = [&](int at_x, int at_y) { return level->blocked(centre(at_x), centre(at_y), 0x04); };
        PetNears out;
        for (Hero* other : heroes)
            if (may_strike(*other)) out.players.push_back(other);
        if (!mode_live(searcher)) return out;   // FUN_005dcf70 0x5dcf85: FUN_005541b0 on the searcher
        const auto entry_of = [&](std::size_t index) {
            if (index < monsters.size()) {
                const auto& other = monsters[index];
                if (other.type < 0 || std::size_t(other.type) >= game_data->monsters.types.size())
                    return d2d::rules::NearFoe{ .monster = true, .dead = true, .skip = true };
                const auto& other_type = game_data->monsters.types[std::size_t(other.type)];
                const int foe_x = sub(other.unit.x), foe_y = sub(other.unit.y);
                d2d::rules::NearFoe entry{ d2d::rules::near_distance(foe_x - pet_x, foe_y - pet_y, other_type.size), other.align, other_type.threat,
                                           false, true, !mode_attackable(other), town };   // FUN_005dca70: FUN_005541b0 + unit flag 0x4
                entry.blocked = need_sight && entry.distance <= 0x23 && d2d::rules::sight_blocked(foe_x, foe_y, other_type.size, pet_x, pet_y, size, wall);
                return entry;
            }
            const auto& player = out.players[index - monsters.size()]->player;
            const int foe_x = sub(player.x), foe_y = sub(player.y);
            d2d::rules::NearFoe entry{ d2d::rules::near_distance(foe_x - pet_x, foe_y - pet_y, 2), 2, 14, false, false, false, town };
            entry.hostile = true;
            entry.blocked = need_sight && entry.distance <= 0x23 && d2d::rules::sight_blocked(foe_x, foe_y, 2, pet_x, pet_y, size, wall);
            return entry;
        };
        if (ordered) {
            std::vector<int> rooms;
            for (const auto& [room_level, near_room] : near_rooms(*game_data, *level, searcher.unit.x, searcher.unit.y))
                if (room_level == level) rooms.push_back(near_room);
            restamp();                                               // the lists as they stand now (FUN_0064c2c0 re-files a unit as it changes rooms)
            std::vector<d2d::rules::RoomUnit> listed;
            listed.reserve(monsters.size() + out.players.size());
            for (const auto& other : monsters) listed.push_back({ room_of(*level, other.unit.x, other.unit.y), true, other.unit.room_stamp });
            for (const Hero* other : out.players) listed.push_back({ room_of(*level, other->player.x, other->player.y), true, other->player.room_stamp });
            out.near_of = d2d::rules::room_order(listed, rooms);
        } else {
            out.near_of.resize(monsters.size() + out.players.size());
            for (std::size_t index = 0; index < out.near_of.size(); ++index) out.near_of[index] = int(index);
        }
        out.nears.reserve(out.near_of.size());
        for (const int index : out.near_of) out.nears.push_back(entry_of(std::size_t(index)));
        return out;
    }

// A pet's ranged shot (Pet::ranged, its variant's row) from where it stands at (at_x, at_y): the owner's
// credit on a monster, the pet's on a player (Missile::pet).
auto Fight::pet_shoot(Pet& pet, const GameData::MissileInfo& missile_info, float at_x, float at_y, std::uint32_t now_ms) -> void {
        const auto& unit = pet.monster.unit;
        Missile shot{ &missile_info, unit.x, unit.y, 0, 0, 0, now_ms, now_ms + std::uint32_t(std::max(missile_info.range, 1)) * 40, {} };
        const float dx = at_x - unit.x, dy = at_y - unit.y, distance = std::max(std::hypot(dx, dy), 0.01f);
        shot.velocity_x = dx / distance * missile_speed(missile_info, pet.ranged_level); shot.velocity_y = dy / distance * missile_speed(missile_info, pet.ranged_level);
        shot.dir = missile_facing(unit.x, unit.y, dx, dy); shot.aim_at = { at_x, at_y };
        shot.friendly = true; shot.caster = actor->id; shot.level = pet.ranged_level; shot.skill = pet.ranged; shot.pet = pet.monster.id;
        if (const auto* missile_skill_row = skill_named(missile_info.skill)) shot.skill = missile_skill_row->id;   // 'hydra' carries the Hydra skill's damage
        seed_made(shot);
        pending.push_back(std::move(shot));
    }

// A pet's attack tick (FUN_005539b0) at a hostile player: its ranged shot as at a monster (pet_shoot), else its
// swing within melee reach, rolled on their defence (player_struck, their seed's block) as at a monster
// (pet_swing; a Shadow's its gear's blow, shadow_gear_fighter), a Fire Golem's fire through their fire
// resistance, into their frame (pet_hits_player).
auto Fight::pet_attack_player(Pet& pet, Hero& struck, std::uint32_t now_ms) -> void {
        auto& monster = pet.monster;
        if (const auto* missile_info = pet.ranged >= 0 ? pet_missile(*game_data->skills.get(pet.ranged), pet.variant) : nullptr) {
            pet_shoot(pet, *missile_info, struck.player.x, struck.player.y, now_ms);
            return;
        }
        if (!blow_reaches(*game_data, level, monster, struck.player, -1)) return;
        const auto target = player_struck(struck);
        auto blow = pet.mirror ? d2d::rules::player_blow(shadow_fighter(pet, shadow_gear_fighter(pet, false)), target, monster.stats.level, monster.seed, {}, nullptr, &struck.seed)
                               : d2d::rules::player_blow(pet_swing(pet), target, monster.stats.level, monster.seed, {}, nullptr, &struck.seed);
        add_pet_fire(pet, blow, target.res[2]);
        pet_hits_player(pet, struck, blow, now_ms, true);
    }

auto Fight::pet_foe_unit(const Pet& pet, int& size) const -> const UnitState* {
        if (pet.target_hero >= 0) {
            const Hero* hero = hero_of(pet.target_hero);
            size = 2;
            return hero ? &hero->player : nullptr;
        }
        if (pet.target < 0 || std::size_t(pet.target) >= monsters.size()) return nullptr;
        const auto& foe = monsters[std::size_t(pet.target)];
        size = game_data->monsters.types[std::size_t(foe.type)].size;
        return &foe.unit;
    }

// A NecroPet's frame outside an attack (the golems, the Valkyrie, the
// skeletons and mages): a walk goes on (a walk at its foe ends in reach),
// then at its think rules::necropet_think. The foe is FUN_005dd7f0's for a
// good monster: mode 5 over the near rooms' monsters and the players its owner
// is hostile to (pet_nears; rules::search_near:
// a threat of 2 or more first, else the rest, within 0x23), sight needed
// in a preset room that isn't Outdoors, or once after a walk at a foe found
// no path (flag 0x40); its melee think_melee, its line FUN_005dc640.
// A teleport is room_teleport (mode 3).
// The crowd is pet_crowd's. The search walks the near rooms' units in their
// lists' order (room_order); the owner's path target and planned target
// (+0x10 / +0x18, SP1 / SP3) are Hero::target_x and player.goal_x.
// At a player (Pet::target_hero) it walks, swings and shoots as at a monster (pet_attack_player).
auto Fight::necropet_turn(Pet& pet, std::uint32_t now_ms, float elapsed, const Crowd& crowd) -> void {
        auto& monster = pet.monster;
        auto& unit = monster.unit;
        const auto& type_info = game_data->monsters.types[std::size_t(monster.type)];
        const int difficulty = std::clamp(actor->character.header.active_difficulty(), 0, 2);
        auto sub = [](float cells) { return int(std::floor(cells * 5)); };
        auto centre = [](int subtile) { return (float(subtile) + 0.5f) / 5; };
        if (pet_walking(pet, now_ms, elapsed, crowd)) return;
        const int pet_x = sub(unit.x), pet_y = sub(unit.y), size = std::max(type_info.size, 1);
        const bool town = d2d::rules::level_ids::is_town(level->id);
        // The foe (FUN_005dd7f0 -> FUN_005dd0b0 mode 5).
        const int room = room_of(*level, unit.x, unit.y);
        const auto* in_room = room >= 0 && std::size_t(room) < level->rooms.size() ? &level->rooms[std::size_t(room)] : nullptr;   // the camp has none
        const bool indoor = in_room && in_room->kind == 2
            && !(std::size_t(in_room->def) < game_data->prest_outdoors.size() && game_data->prest_outdoors[std::size_t(in_room->def)]);
        const bool need_sight = std::exchange(monster.force_sight, false) || indoor;
        // FUN_005dd0b0 (mode 5; the Shadow Master's mode 1) over its near rooms' units in their lists' order: a unit
        // outside those isn't seen (pet_nears).
        const auto search = pet_nears(monster, size, need_sight, true);
        const auto pick = d2d::rules::search_near(search.nears, 2, need_sight);
        const int picked = pick.target >= 0 ? pick.target : pick.second;
        const int found_unit = picked >= 0 ? search.near_of[std::size_t(picked)] : -1;
        Hero* const found_player = found_unit >= int(monsters.size()) ? search.players[std::size_t(found_unit) - monsters.size()] : nullptr;
        const int found = found_player ? -1 : found_unit;          // a monster's index
        const UnitState* found_at = found_player ? &found_player->player : found >= 0 ? &monsters[std::size_t(found)].unit : nullptr;
        // State 0x3c is decrepify: a monster's Decrepify on the pet (pet.curse).
        const auto* curse = game_data->skills.get(pet.curse.skill);
        const bool slowed = curse && now_ms < pet.curse.until && curse->auratarget == "decrepify";
        d2d::rules::PetView view{ .x = pet_x, .y = pet_y, .size = size, .owner_x = sub(actor->player.x), .owner_y = sub(actor->player.y), .owner_mode = actor->owner_mode,
                                  .cur_x = sub(actor->target_x), .cur_y = sub(actor->target_y),
                                  .end_x = sub(actor->player.goal_x), .end_y = sub(actor->player.goal_y),
                                  .ring = actor->footsteps, .cursor = actor->footstep_cursor, .arrive_x = actor->warp_spot.first, .arrive_y = actor->warp_spot.second,
                                  .town = town, .velocity = type_info.velocity, .run = type_info.run, .slowed = slowed };
        view.pets = int(std::ranges::count_if(actor->pets, [](const Pet& other) { return other.monster.alive(); }));
        view.crowd = pet_crowd(pet);
        if (found_at) {
            view.foe = true;
            view.foe_x = sub(found_at->x); view.foe_y = sub(found_at->y);
            view.foe_distance = pick.target >= 0 ? pick.best : pick.second_best;
            view.foe_melee = think_melee(*game_data, level, monster, *found_at, found_player ? -1 : monsters[std::size_t(found)].type);
            view.clear = d2d::rules::pet_line_clear(pet_x, pet_y, size, view.foe_x, view.foe_y,
                                                    [&](int at_x, int at_y) { return level->blocked(centre(at_x), centre(at_y), 0x805); });
        }
        auto area_at = [&](int from_x, int from_y, int x, int y) { return int(area_id_at(*game_data, *level, centre(from_x), centre(from_y), centre(x), centre(y))); };   // FUN_0061b130
        std::vector<std::pair<float, float>> route;
        auto try_move = [&](const d2d::rules::MercMove& move) {
            if (move.unit != 0) return found_at && set_off(*level, unit, found_at->x, found_at->y, true, crowd, move.type, move.steps ? move.steps : 5);
            route = move_route(*level, unit, pet_x, pet_y, move, crowd);
            return !route.empty();
        };
        using Kind = d2d::rules::PetAct::Kind;
        const auto act = d2d::rules::necropet_think(view, monster.seed, area_at, try_move, [&] { return room_teleport(*game_data, *level, crowd, spawning, unit); });
        monster.force_sight = act.unreachable;
        const int aidel = type_info.diff[std::size_t(difficulty)].aidel > 0 ? type_info.diff[std::size_t(difficulty)].aidel : 15;
        if (act.kind == Kind::moved || act.kind == Kind::chase) {
            set_mode(*game_data, monster, act.move.mode == d2d::rules::kMonsterRun ? "RN" : "WL", now_ms);
            if (act.kind != Kind::chase) unit.path = route;
            unit.walking = true;
            if (act.kind == Kind::moved) { unit.goal_x = centre(act.move.x); unit.goal_y = centre(act.move.y); unit.budget = 0x14; unit.path_points = int(route.size()); unit.to_unit = false; }
            monster.move_pct = act.move.pct;
            pet.chase = act.kind == Kind::chase;
            pet.target = pet.chase ? found : -1;
            pet.target_hero = pet.chase && found_player ? found_player->id : -1;
            pet.to_owner = false;
        } else if (act.kind == Kind::swing && found_at) {
            pet.target = found;
            pet.target_hero = found_player ? found_player->id : -1;
            turn_to(unit, found_at->x.subtile(), found_at->y.subtile());
            unit.path.clear(); unit.walking = false;
            set_mode(*game_data, monster, "A1", now_ms);
            monster.struck = false;
        } else if (act.kind == Kind::teleport) {                    // put already (necropet_think's teleport)
            unit.path.clear(); unit.walking = false;
            set_mode(*game_data, monster, "NU", now_ms);
            monster.next_act = now_ms + 5 * 40;
        } else {
            monster.next_act = now_ms + std::uint32_t(act.kind == Kind::stand ? act.frames : aidel) * 40;
        }
    }

// FUN_005ddc30's foe for a pet: FUN_005dd0b0 mode 6 (FUN_005dcbd0, as a
// monster's second target and the merc's: rules::search_sight): the near
// rooms' monsters and hostile players interleaved newest first
// (FUN_005dce60: rules::room_order / UnitState::room_stamp), mode-live and
// attackable (FUN_005dc970 -> FUN_005541b0 + FUN_00451f30 flag 0x04),
// bounds-checked monster class, out of town, the line from them (mask 4)
// tested under 0x31; FUN_005dd510 then asks a pet (a monster, not a player)
// for a path to the primary (rules::path_found). No skill-set target
// (FUN_005dd610): d2d's pets have none. FUN_005dc970 takes a player too,
// FUN_00554200's foe: each player the owner is hostile to, threat 14, size 2.
auto Fight::pet_second_foe(const Monster& searcher, int size, const Crowd& crowd, int& gap, std::span<Hero* const> players) const -> int {
        gap = 0x7fffffff;
        if (!mode_live(searcher)) return -1;   // FUN_005dc970 0x5dc99c: FUN_005541b0 on the searcher
        auto sub = [](float cells) { return int(std::floor(cells * 5)); };
        auto centre = [](int subtile) { return (float(subtile) + 0.5f) / 5; };
        const auto& unit = searcher.unit;
        const float x = unit.x, y = unit.y;
        const int pet_x = sub(x), pet_y = sub(y);
        const bool town = d2d::rules::level_ids::is_town(level->id);
        const auto wall = [&](int at_x, int at_y) { return level->blocked((float(at_x) + 0.5f) / 5, (float(at_y) + 0.5f) / 5, 0x04); };
        std::vector<int> rooms;
        for (const auto& [room_level, near_room] : near_rooms(*game_data, *level, x, y))
            if (room_level == level) rooms.push_back(near_room);
        std::vector<d2d::rules::RoomUnit> listed;
        listed.reserve(monsters.size() + players.size());
        for (const auto& other : monsters)
            listed.push_back({ room_of(*level, other.unit.x, other.unit.y),
                               other.type >= 0 && std::size_t(other.type) < game_data->monsters.types.size(),
                               other.unit.room_stamp });
        for (const Hero* player : players)
            listed.push_back({ room_of(*level, player->player.x, player->player.y), true, player->player.room_stamp });
        std::vector<d2d::rules::SightFoe> sight_foes;
        std::vector<int> sight_index;
        for (const int index : d2d::rules::room_order(listed, rooms)) {
            if (std::size_t(index) < monsters.size()) {
                const auto& other = monsters[std::size_t(index)];
                const auto& other_type = game_data->monsters.types[std::size_t(other.type)];
                const int foe_x = sub(other.unit.x), foe_y = sub(other.unit.y);
                auto& entry = sight_foes.emplace_back(d2d::rules::SightFoe{ d2d::rules::near_distance(foe_x - pet_x, foe_y - pet_y, other_type.size), other_type.threat,
                                                                            mode_attackable(other) && !town && !d2d::rules::friends(2, other.align) });
                entry.blocked = entry.enemy && entry.distance < 0x31 && d2d::rules::sight_blocked(foe_x, foe_y, other_type.size, pet_x, pet_y, size, wall);
                sight_index.push_back(index);
            } else {
                const auto& player = players[std::size_t(index) - monsters.size()]->player;
                const int foe_x = sub(player.x), foe_y = sub(player.y);
                auto& entry = sight_foes.emplace_back(d2d::rules::SightFoe{ d2d::rules::near_distance(foe_x - pet_x, foe_y - pet_y, 2), 14, !town });
                entry.blocked = entry.enemy && entry.distance < 0x31 && d2d::rules::sight_blocked(foe_x, foe_y, 2, pet_x, pet_y, size, wall);
                sight_index.push_back(index);
            }
        }
        const auto path_to_primary = [&](int pick) {
            const auto picked = std::size_t(sight_index[std::size_t(pick)]);
            const auto& foe = picked < monsters.size() ? monsters[picked].unit : players[picked - monsters.size()]->player;
            return d2d::rules::path_found(pet_x, pet_y, sub(foe.x), sub(foe.y), searcher.path_steps, [&](int at_x, int at_y) {
                return level->unit_blocked(centre(at_x), centre(at_y), unit.shape) || crowd.at(centre(at_x), centre(at_y), &unit);
            });
        };
        const int chosen = d2d::rules::sight_choice(sight_foes, d2d::rules::search_sight(sight_foes), path_to_primary, gap);
        return chosen >= 0 ? sight_index[std::size_t(chosen)] : -1;
    }

// The Blade Sentinel's blade, made once by its think (FUN_005ea540, 0x5ea660): FUN_0056ede0 with EDX its
// owner (the player: its damage and weapon are the player's, FUN_0064b860) at the pet's subtile, its
// Skill1's srvmissilea (row +0x48) at its level, then FUN_00621ce0 records the pet as the unit it rides
// (do 20). The pet takes the owner's attack rating (stat 0x13, FUN_00622560) and item_tohit_percent plus
// the weapon's mastery (0x77, FUN_00645830): the blade's to-hit is the owner's, as d2d rolls it.
auto Fight::pet_blade(Pet& pet, std::uint32_t now_ms) -> void {
        const auto& type_info = game_data->monsters.types[std::size_t(pet.monster.type)];
        const auto* skill1 = skill_named(type_info.skill[0]);
        if (!skill1) return;
        const auto row = game_data->missiles.find(skill1->srvmissilea);
        if (row == game_data->missiles.end()) return;
        const float x = (std::floor(pet.monster.unit.x * 5) + 0.5f) / 5, y = (std::floor(pet.monster.unit.y * 5) + 0.5f) / 5;
        launch(row->second, *skill1, std::max(pet.level, 1), x, y, 0, 0, 10, now_ms).rider = pet.monster.id;
    }

// The corpse a pet's think sees. FUN_005d2f80 has two callers, Fenris's think
// (FUN_005ed2a0, 0x5ed5c0: radius 10) and the cycle vines' (FUN_005ec8c0,
// 0x5ec9cb: its Skill1's aurarangecalc, Skills +0x64, at its level in it, held
// to 5..50; none without a Skill1, 0x5ec963). Both hand it the pet in EDX, the
// owner on the stack unread: the unit finder (FUN_0065a950, filter 0x1002: a
// corpse) round the pet's own whole subtile, each corpse in when dx^2 + dy^2 <=
// r^2 on whole subtiles (FUN_0065aa40, 0x65aadd; tools/emu/pet_corpse_reach.py).
// The Death Sentry's (FUN_0056e390) is corpse_near round itself; no other think
// searches.
// ponytail: game.exe takes the first corpse of its room walk (FUN_0065ac70) that
// FUN_00623600 and FUN_00554200 pass; d2d the nearest usable_corpse (not traced).
auto Fight::pet_corpse(const Pet& pet) -> int {
        const auto& monster = pet.monster;
        const auto& type_info = game_data->monsters.types[std::size_t(monster.type)];
        if (type_info.ai_name == "DeathSentry") return corpse_near(monster.unit.x, monster.unit.y);
        int radius = 10;
        if (type_info.ai_name == "CycleOfLife") {
            const auto* skill1 = skill_named(type_info.skill[0]);
            if (!skill1) return -1;
            int skill1_level = 1;                                      // its level in Skill1: the summon's sumsk calc
            if (const auto* summoning = game_data->skills.get(pet.skill))
                for (const auto& [given_id, given_level] : d2d::rules::summon_skill_levels(game_data->skills, *summoning, calc_env(), pet.level))
                    if (given_id == skill1->id) skill1_level = given_level;
            radius = std::clamp(calc(*skill1, skill1->aurarange, skill1_level), 5, 0x32);   // never 0 or less (0x5eca10)
        } else if (type_info.ai_name != "DruidWolf") {
            return -1;
        }
        const int from_x = monster.unit.x.subtile(), from_y = monster.unit.y.subtile();
        int best = -1;
        std::int64_t best_distance = 0;
        for (std::size_t i = 0; i < monsters.size(); ++i) {
            const auto& corpse = monsters[i];
            const int dx = corpse.unit.x.subtile() - from_x, dy = corpse.unit.y.subtile() - from_y;
            if (!corpse.usable_corpse() || !d2d::rules::area_reach(dx, dy, radius)) continue;
            const std::int64_t distance = std::int64_t(dx) * dx + std::int64_t(dy) * dy;
            if (best < 0 || distance < best_distance) { best = int(i); best_distance = distance; }
        }
        return best;
    }

// A traced pet's frame outside an attack (rules::traced_pet_ai): a walk
// goes on, then at its think the AI's rules::*_think on a PetScene, its
// follows and follow-or-fight tests by rules::PetFollow as NecroPet's. The
// units: the foe of the mode 5 search (necropet_turn's), the corpse near the
// owner (Fenris: 10 subtiles; the cycle vines: their skill's calc, 5..50)
// or near the Death Sentry. The AI driver's target is that foe too; the
// Vines' and the Sentries' `foe2` is FUN_005ddc30's (0x5ddc30), below.
// The foe2 poisoned (state 2: its poison running), the pet under
// Decrepify (0x3c), the owner's life / mana in 256ths.
// Fenris's rage is pet_cast's (its buff, fenris_rage). Blade Sentinel's
// bladecreeper walks its line (Pet::line) and carries its blade (pet_blade).
// The Shadows: the Warrior's scene and the Master's think below.
auto Fight::pet_think_turn(Pet& pet, std::uint32_t now_ms, float elapsed, const Crowd& crowd) -> void {
        using d2d::rules::PetUnit;
        auto& monster = pet.monster;
        auto& unit = monster.unit;
        if (pet_walking(pet, now_ms, elapsed, crowd)) return;
        const auto& type_info = game_data->monsters.types[std::size_t(monster.type)];
        const int difficulty = std::clamp(actor->character.header.active_difficulty(), 0, 2);
        auto sub = [](float cells) { return int(std::floor(cells * 5)); };
        auto centre = [](int subtile) { return (float(subtile) + 0.5f) / 5; };
        const int size = std::max(type_info.size, 1);
        const bool town = d2d::rules::level_ids::is_town(level->id);
        // The foe (as necropet_turn's, the hostile players among the monsters, in their list's order).
        const int room = room_of(*level, unit.x, unit.y);
        const auto* in_room = room >= 0 && std::size_t(room) < level->rooms.size() ? &level->rooms[std::size_t(room)] : nullptr;   // the camp has none
        const bool indoor = in_room && in_room->kind == 2
            && !(std::size_t(in_room->def) < game_data->prest_outdoors.size() && game_data->prest_outdoors[std::size_t(in_room->def)]);
        const bool need_sight = std::exchange(monster.force_sight, false) || indoor;
        const int pet_x = sub(unit.x), pet_y = sub(unit.y);
        const auto wall = [&](int at_x, int at_y) { return level->blocked(centre(at_x), centre(at_y), 0x04); };
        // The units by index: a monster's, or past the monsters a player its owner is hostile to (pet_nears).
        const auto search = pet_nears(monster, size, need_sight, false);
        const auto pick = d2d::rules::search_near(search.nears, 2, need_sight);
        const int found = pick.target >= 0 ? pick.target : pick.second;
        const auto player_of = [&](int index) -> Hero* { return index >= int(monsters.size()) ? search.players[std::size_t(index) - monsters.size()] : nullptr; };
        const auto spot_of = [&](int index) -> const UnitState& { const Hero* player = player_of(index); return player ? player->player : monsters[std::size_t(index)].unit; };
        const auto size_of = [&](int index) { return player_of(index) ? 2 : game_data->monsters.types[std::size_t(monsters[std::size_t(index)].type)].size; };
        const auto type_of = [&](int index) { return player_of(index) ? -1 : monsters[std::size_t(index)].type; };
        // The Vines', the AssassinSentry's and the DeathSentry's foe2 is
        // FUN_005ddc30's (FUN_005ec6c0, FUN_005ea3d0, FUN_005ea980 call it);
        // the others' PetUnit::foe2 is the driver's target, the mode 5 foe.
        const bool own_search = type_info.ai_name == "Vines" || type_info.ai_name == "AssassinSentry" || type_info.ai_name == "DeathSentry";
        int second_gap = 0x7fffffff;
        const int second = own_search ? pet_second_foe(monster, size, crowd, second_gap, search.players) : found;
        // The corpse (pet_corpse), and the reach the Death Sentry's blast halves (scene.radius).
        const auto* summoning = game_data->skills.get(pet.skill);
        const int corpse_reach = summoning && type_info.ai_name != "DruidWolf" ? std::clamp(d2d::rules::eval_calc(game_data->skills, summoning->calc[0], calc_env(), summoning->id, monster.stats.level), 5, 0x32) : 10;
        const int corpse = pet_corpse(pet);
        std::array<int, 6> index{ -1, -1, -1, found, second, corpse };   // by PetUnit: a unit's index (a corpse a monster's)
        d2d::rules::PetScene scene;
        scene.cls = monster.npc.hc_idx; scene.owner_id = 1; scene.owner_mode = actor->owner_mode; scene.town = town; scene.frame = int(now_ms / 40);
        std::array<int, 6> sizes{ 0, size, 2, 0, 0, 0 };
        scene.spot[1] = { pet_x, pet_y };
        scene.spot[2] = { sub(actor->player.x), sub(actor->player.y) };
        for (std::size_t k = 3; k < 6; ++k)
            if (index[k] >= 0) {
                const auto& other = spot_of(index[k]);
                scene.spot[k] = { sub(other.x), sub(other.y) };
                sizes[k] = size_of(index[k]);
            }
        for (std::size_t from = 1; from < 6; ++from)
            for (std::size_t to = 1; to < 6; ++to) {
                const auto [from_x, from_y] = scene.spot[from];
                const auto [to_x, to_y] = scene.spot[to];
                scene.gap[from][to] = d2d::rules::merc_gap(from_x, from_y, sizes[from], to_x, to_y);
                const int shrink = sizes[from] / 2 + sizes[to] / 2;        // FUN_006416d0
                const int across = std::max(std::abs(to_x - from_x) - shrink, 0), down = std::max(std::abs(to_y - from_y) - shrink, 0);
                scene.distance[from][to] = (across <= down ? across + down * 2 : down + across * 2) / 2;
            }
        if (found >= 0) {
            const auto [foe_x, foe_y] = scene.spot[3];
            scene.foe = scene.driver = true;
            scene.foe_distance = scene.driver_distance = pick.target >= 0 ? pick.best : pick.second_best;
            scene.foe_melee = scene.driver_melee = think_melee(*game_data, level, monster, spot_of(found), type_of(found));
            scene.clear[3] = d2d::rules::pet_line_clear(pet_x, pet_y, size, foe_x, foe_y, [&](int at_x, int at_y) { return level->blocked(centre(at_x), centre(at_y), 0x805); });
        }
        if (second >= 0) {
            const auto [foe_x, foe_y] = scene.spot[4];
            scene.foe2 = true;
            scene.foe2_distance = own_search ? second_gap : scene.foe_distance;
            scene.foe2_melee = think_melee(*game_data, level, monster, spot_of(second), type_of(second));
            scene.clear[4] = d2d::rules::pet_line_clear(pet_x, pet_y, size, foe_x, foe_y, [&](int at_x, int at_y) { return level->blocked(centre(at_x), centre(at_y), 0x805); });
            if (const Hero* player = player_of(second)) {               // a player's poison is a poison regen entry (Hero::regen)
                scene.poison_resist = player_struck(*player).res[5];
                scene.poisoned = std::ranges::any_of(player->regen, [&](const Hero::Regen& entry) { return entry.poison && now_ms < entry.until; });
            } else {
                scene.poison_resist = target_of(std::size_t(second)).res[5];
                scene.poisoned = now_ms < monsters[std::size_t(second)].poison_until;   // state 2 while its poison runs
            }
        }
        for (std::size_t k = 3; k < 6; ++k) {
            if (index[k] < 0) continue;
            scene.melee_of[k] = think_melee(*game_data, level, monster, spot_of(index[k]), type_of(index[k]));
            scene.dying[k] = !player_of(index[k]) && !monsters[std::size_t(index[k])].alive();   // a hostile player isn't dying (may_strike)
        }
        scene.nearby = corpse >= 0;
        scene.corpse_id = corpse >= 0 ? monsters[std::size_t(corpse)].id : 0;
        scene.radius = corpse_reach * 2;
        scene.skill_level = std::max(monster.stats.level, 1);
        {
            using namespace d2d::d2s;
            // Stats 6 / 8 against FUN_00625d10 / FUN_00625d60 (stats 7 / 9), all
            // in 256ths.
            scene.life = int(actor->character.stats.values[kLife]); scene.max_life = int(actor->character.stats.values[kMaxLife]);
            scene.mana = int(actor->character.stats.values[kMana]); scene.max_mana = int(actor->character.stats.values[kMaxMana]);
        }
        const auto& per_difficulty = type_info.diff[std::size_t(difficulty)];
        for (std::size_t k = 0; k < 5; ++k) scene.aip[k] = per_difficulty.aip[k];
        const auto* skill1 = skill_named(type_info.skill[0]);
        const auto* skill2 = skill_named(type_info.skill[1]);
        scene.skill1 = skill1 ? skill1->id : -1; scene.skill2 = skill2 ? skill2->id : -1;
        scene.mode1 = monster_mode(type_info.sk_mode[0], 4); scene.mode2 = monster_mode(type_info.sk_mode[1], 4);
        scene.skill_mode = scene.mode1;
        // State 0x3c is decrepify: a monster's Decrepify on the pet (pet.curse).
        if (const auto* curse = game_data->skills.get(pet.curse.skill); curse && now_ms < pet.curse.until) scene.slowed = curse->auratarget == "decrepify";
        // State 0x8a is fenris_rage: Fenris Rage's buff (pet_cast).
        scene.raging = std::ranges::any_of(pet.buffs, [&](const SelfState& buff) {
            const auto* row = game_data->skills.get(buff.skill);
            return row && row->aurastate == "fenris_rage" && now_ms < buff.until;
        });
        scene.velocity = type_info.velocity; scene.run = type_info.run;
        // Blade Sentinel's (FUN_005ea540): its line's two ends, and its last frame's span, its Skill1's
        // calc4 (row +0x144) at its level in it (the cast's, FUN_005d5e10 gives it).
        scene.ends = pet.lined; scene.end = pet.line;
        if (type_info.ai_name == "BladeCreeper" && skill1) scene.skill_calc = calc(*skill1, skill1->calc[3], std::max(pet.level, 1));
        else if (type_info.ai_name == "Raven" && skill1) {
            // FUN_005ecc10 (0x5ecc65..0x5ecc98): owner's current Skill1 level into FUN_004efcb0 (Param5 + (lvl - 1) * Param6).
            const int owner_lvl = skill_level ? skill_level(skill1->id) : pet.level;
            scene.skill_calc = d2d::rules::raven_hits(skill1->par[4], skill1->par[5], owner_lvl);
        }
        // How it follows: PetFollow on its PetView (as NecroPet's).
        d2d::rules::PetView view{ .x = pet_x, .y = pet_y, .size = size, .owner_x = sub(actor->player.x), .owner_y = sub(actor->player.y), .owner_mode = actor->owner_mode,
                                  .cur_x = sub(actor->target_x), .cur_y = sub(actor->target_y),
                                  .end_x = sub(actor->player.goal_x), .end_y = sub(actor->player.goal_y),
                                  .ring = actor->footsteps, .cursor = actor->footstep_cursor, .arrive_x = actor->warp_spot.first, .arrive_y = actor->warp_spot.second,
                                  .town = town, .velocity = type_info.velocity, .run = type_info.run, .slowed = scene.slowed };
        view.pets = int(std::ranges::count_if(actor->pets, [](const Pet& other) { return other.monster.alive(); }));
        view.crowd = pet_crowd(pet);
        auto area_under = [&](int from_x, int from_y, int x, int y) { return int(area_id_at(*game_data, *level, centre(from_x), centre(from_y), centre(x), centre(y))); };   // FUN_0061b130
        std::vector<std::pair<float, float>> route;
        int chased = -1;
        auto move_pet = [&](const d2d::rules::MercMove& move) {
            if (move.unit != 0) {
                // Its type and steps (a circle round the owner: 5 / 6, FUN_005ecbc0) its path's, re-paths too.
                const int steps = move.steps ? move.steps : 5;
                if (move.unit == int(PetUnit::owner)) return set_off(*level, unit, actor->player.x, actor->player.y, true, crowd, move.type, steps);
                const int unit_at = index[std::size_t(move.unit)];
                if (unit_at < 0 || !set_off(*level, unit, spot_of(unit_at).x, spot_of(unit_at).y, true, crowd, move.type, steps)) return false;
                chased = unit_at;
                return true;
            }
            route = move_route(*level, unit, pet_x, pet_y, move, crowd);
            return !route.empty();
        };
        struct World {
            decltype(move_pet)& move_to;
            d2d::rules::PetView& view;
            d2d::rules::Rng& seed;
            decltype(area_under)& area_of;
            std::function<bool()> teleport_to;
            d2d::rules::PetAct last;
            bool try_move(const d2d::rules::MercMove& move) { return move_to(move); }
            bool follow(int mode, bool run, int pct, int reach) {
                d2d::rules::PetFollow follower(view, seed, area_of, move_to);
                follower.teleport = teleport_to;
                const bool took = follower.follow(mode, run, pct, reach);
                last = follower.act;
                return took;
            }
            bool decide(PetUnit foe, bool melee, bool stay, int reach) {
                d2d::rules::PetFollow follower(view, seed, area_of, move_to);
                follower.teleport = teleport_to;
                const bool took = follower.decide(foe != PetUnit::none, melee, stay, reach);
                last = follower.act;
                return took;
            }
            bool teleport() { return teleport_to(); }
            std::function<void()> give;
            void give_hands() { give(); }
            [[nodiscard]] d2d::rules::PetAct followed() const { return last; }
        };
        World world{ move_pet, view, monster.seed, area_under, [&] { return room_teleport(*game_data, *level, crowd, spawning, unit); }, {} };
        const auto& ai_name = type_info.ai_name;
        // The Shadow Warrior: the owner's left / right skills (given when its
        // think gets that far, at FUN_005eaf00's level: give_hands), its
        // class, and what Attack and each hand are to its AI (FUN_005ead50 /
        // FUN_005eabf0) once given.
        std::function<void()> give_hands = [] {};
        if (ai_name == "ShadowWarrior") {
            const auto hand = [&](std::uint32_t id) { return game_data->skills.get(int(id)) ? int(id) : -1; };
            scene.left = hand(actor->character.header.left_skill); scene.right = hand(actor->character.header.right_skill);
            scene.owner_class = std::clamp(actor->character.character_class, 0, 6);
            const auto hand_level = [&](int id) { return d2d::rules::shadow_hand_level(pet.ctrl[2], skill_level ? skill_level(id) : 1); };
            give_hands = [this, &pet, hand_level, left = scene.left, right = scene.right] { for (const int id : { left, right }) shadow_give(pet, id, hand_level(id)); };
            scene.pet_attack = std::ranges::contains(pet.skill_list, 0, &d2d::rules::ShadowListed::id);
            scene.aip8_nightmare = type_info.diff[1].aip[7]; scene.aip8_hell = type_info.diff[2].aip[7];
            const std::array<int, 3> hands{ 0, scene.left, scene.right };
            for (std::size_t k = 0; k < hands.size(); ++k) {
                auto& entry = scene.skills[k];
                entry = { .id = hands[k] };
                const auto* row = game_data->skills.get(hands[k]);
                const auto listed = std::ranges::find(pet.skill_list, hands[k], &d2d::rules::ShadowListed::id);
                const bool given = k > 0;                                    // a hand: as it will be once given
                if (!row || (!given && listed == pet.skill_list.end())) continue;
                const int lvl = std::max(given ? hand_level(hands[k]) : listed->level, 1);
                entry.cls = skill_class(*row);
                const auto held = std::ranges::find(pet.charges, hands[k], &Charge::skill);
                const bool buffed = std::ranges::contains(pet.buffs, hands[k], &SelfState::skill);
                const bool charged = !row->aurastate.empty() && (held != pet.charges.end() || buffed);   // in its aurastate: a buff on, or a charge-up's charges
                bool target_in = false;                                      // the driver's target in its auratargetstate (its curse / cry's)
                if (found >= 0 && !row->auratarget.empty()) {
                    if (const Hero* player = player_of(found)) {           // a player's curses (Hero::curses)
                        for (const auto& effect : player->curses)
                            if (const auto* effect_skill = game_data->skills.get(effect.skill); effect_skill && effect_skill->auratarget == row->auratarget && now_ms < effect.until) target_in = true;
                    } else {
                        for (const auto& effect : monsters[std::size_t(found)].curse_and_states())
                            if (const auto* effect_skill = game_data->skills.get(effect.skill); effect_skill && effect_skill->auratarget == row->auratarget && now_ms < effect.until) target_in = true;
                    }
                }
                entry.ai_ok = d2d::rules::shadow_ai_may_use(shadow_may_have(row, type_info, *game_data->skills.get(pet.skill)), row->aitype, scene.driver_melee, scene.driver,
                                                            charged, target_in, row->progressive, held != pet.charges.end() ? std::optional<int>(held->count) : std::nullopt);
                entry.mana = d2d::rules::ai_mana_cost(row->mana, row->lvlmana, row->manashift, lvl);   // FUN_006459f0
                entry.kind = listed != pet.skill_list.end() ? listed->kind : skill_kind(*row, missile_weapon(*game_data, game_data->look_of(pet.gear)));
                entry.mode = listed != pet.skill_list.end() ? listed->mode : monster_mode(row->monanim);
                entry.delay = d2d::rules::eval_calc(game_data->skills, row->delay, calc_env(), row->id, lvl);
            }
            scene.skills[3] = { .id = -2 };
        }
        world.give = std::move(give_hands);
        d2d::rules::PetBrain brain(scene, monster.seed, pet.ctrl, world);
        // The Shadow Master (shadows.hpp) on the units round it: the pet, its
        // owner, the monsters in its near rooms (FUN_005eb970's FUN_005dd0b0
        // mode 1: room_order), its fellow pets (the traps it counts). Its
        // world turns what it does into a PetAct. A monster's states are its
        // curse / cry (their auratargetstates). units[0] is the pet; the rest
        // go in their rooms' turn, the owner and the fellow pets among the
        // monsters (UnitState::room_stamp). The owner is always listed (the
        // scan measures from it), at the end when it's in none of the rooms.
        // A player its owner is hostile to is a unit of type 0 there, its foe
        // (FUN_00554200), never worth chasing (FUN_005eb650 takes monsters).
        auto master_think = [&] {
            using d2d::rules::ShadowUnit;
            const auto shadow_mon_id = [&](const Monster& mon) -> int {
                if (mon.type < 0 || std::size_t(mon.type) >= game_data->monsters.types.size()) return -1;
                const int base = game_data->monsters.types[std::size_t(mon.type)].base;
                const int row = base >= 0 ? base : mon.type;
                if (game_data->mon_bin.empty()) return row;
                static constexpr std::array<std::size_t, 6> kTrapBins{ 0x19a, 0x19b, 0x19c, 0x19d, 0x19f, 0x1a0 };
                for (const std::size_t bin_id : kTrapBins)
                    if (bin_id < game_data->mon_bin.size() && int(game_data->mon_bin[bin_id]) == row) return int(bin_id);
                return -1;
            };
            d2d::rules::ShadowMasterScene master;
            auto& units = master.units;
            std::vector<int> monster_of{ -1 };                              // by unit: its index (-1 the pet and owner, -2 a fellow pet)
            int owner_index = -1;
            units.push_back({ .type = 1, .x = pet_x, .y = pet_y, .foe = false });
            std::vector<int> rooms;
            for (const auto& [room_level, near_room] : near_rooms(*game_data, *level, pet.monster.unit.x, pet.monster.unit.y))
                if (room_level == level) rooms.push_back(near_room);
            restamp();                                               // the lists as they stand now (FUN_0064c2c0 re-files a unit as it changes rooms)
            std::vector<d2d::rules::RoomUnit> room_units;                   // the monsters, then the owner, the fellow pets, the hostile players
            for (const auto& other : monsters)
                room_units.push_back({ room_of(*level, other.unit.x, other.unit.y),
                                       !other.gone && other.type >= 0 && std::size_t(other.type) < game_data->monsters.types.size(),
                                       other.unit.room_stamp });
            const auto owner_slot = room_units.size();
            room_units.push_back({ room_of(*level, actor->player.x, actor->player.y), true, actor->player.room_stamp });
            std::vector<const Pet*> fellows;
            for (const auto& fellow : actor->pets)
                if (&fellow != &pet && mode_live(fellow.monster) && fellow.where == level
                    && fellow.monster.type >= 0 && std::size_t(fellow.monster.type) < game_data->monsters.types.size()) {
                    fellows.push_back(&fellow);
                    room_units.push_back({ room_of(*level, fellow.monster.unit.x, fellow.monster.unit.y), true, fellow.monster.unit.room_stamp });
                }
            const auto player_slot = room_units.size();
            for (const Hero* player : search.players) room_units.push_back({ room_of(*level, player->player.x, player->player.y), true, player->player.room_stamp });
            const auto add_owner = [&] {
                owner_index = int(units.size());
                units.push_back({ .type = 0, .x = sub(actor->player.x), .y = sub(actor->player.y), .targetable = false, .foe = false });
                monster_of.push_back(-1);
            };
            for (const int near_index : d2d::rules::room_order(room_units, rooms)) {
                if (std::size_t(near_index) == owner_slot) { add_owner(); continue; }
                if (std::size_t(near_index) >= player_slot) {
                    const auto combined = int(monsters.size() + std::size_t(near_index) - player_slot);
                    const Hero& player = *player_of(combined);
                    const int other_x = sub(player.player.x), other_y = sub(player.player.y);
                    const auto foe = player_struck(player);
                    ShadowUnit entry{ .type = 0, .x = other_x, .y = other_y, .targetable = true, .dying = false, .foe = true,
                                      .melee = think_melee(*game_data, level, monster, player.player, -1),
                                      .worth = false, .blocked = d2d::rules::sight_blocked(pet_x, pet_y, size, other_x, other_y, 2, wall) };
                    entry.resist = { foe.res[0], foe.res[2], foe.res[3], foe.res[1], foe.res[4], foe.res[5] };
                    entry.drain = foe.drain;
                    units.push_back(std::move(entry));
                    monster_of.push_back(combined);
                    continue;
                }
                if (std::size_t(near_index) > owner_slot) {
                    const auto& fellow = *fellows[std::size_t(near_index) - owner_slot - 1];
                    units.push_back({ .type = 1, .x = sub(fellow.monster.unit.x), .y = sub(fellow.monster.unit.y), .targetable = false, .foe = false, .side = true,
                                      .monster_id = shadow_mon_id(fellow.monster) });
                    monster_of.push_back(-2);
                    continue;
                }
                const auto monster_index = std::size_t(near_index);
                const auto& other = monsters[monster_index];
                const int other_x = sub(other.unit.x), other_y = sub(other.unit.y);
                const auto& other_type = game_data->monsters.types[std::size_t(other.type)];
                const bool live = mode_live(other);
                const bool npc = std::size_t(other.type) < game_data->mon_is_npc.size() && game_data->mon_is_npc[std::size_t(other.type)];
                const bool special = other.boss == d2d::rules::Boss::champion || other.boss == d2d::rules::Boss::unique || other.boss == d2d::rules::Boss::superunique;
                const auto foe = target_of(monster_index);
                ShadowUnit entry{ .type = 1, .x = other_x, .y = other_y, .targetable = mode_attackable(other), .dying = !live,
                                  .foe = !d2d::rules::friends(2, other.align),
                                  .melee = think_melee(*game_data, level, monster, other.unit, other.type),
                                  .worth = d2d::rules::shadow_worth(true, !live, npc, other_type.killable,
                                                                    other_type.boss_column, other_type.prime_evil, special),
                                  .side = d2d::rules::friends(2, other.align),
                                  .blocked = d2d::rules::sight_blocked(pet_x, pet_y, size, other_x, other_y, other_type.size, wall),
                                  .monster_id = shadow_mon_id(other) };
                entry.resist = { foe.res[0], foe.res[2], foe.res[3], foe.res[1], foe.res[4], foe.res[5] };   // by EType: none, fire, light, magic, cold, poison
                entry.drain = foe.drain;
                units.push_back(std::move(entry));
                monster_of.push_back(int(monster_index));
            }
            if (owner_index < 0) add_owner();
            units[0].owner = owner_index;
            const auto unit_of = [&](int monster_index) {
                const auto slot = monster_index >= 0 ? std::ranges::find(monster_of, monster_index) : monster_of.end();
                return slot == monster_of.end() ? -1 : int(slot - monster_of.begin());
            };
            int own_target = pet.target >= 0 && std::size_t(pet.target) < monsters.size() && mode_live(monsters[std::size_t(pet.target)]) ? pet.target : -1;
            if (pet.target_hero >= 0)
                for (std::size_t k = 0; k < search.players.size(); ++k)
                    if (search.players[k]->id == pet.target_hero) own_target = int(monsters.size() + k);
            units[0].target = own_target >= 0 ? unit_of(own_target) : -1;
            units[std::size_t(owner_index)].target = actor->attack_mon >= 0 ? unit_of(actor->attack_mon) : -1;
            master.owner = owner_index;
            master.driver = found >= 0 ? unit_of(found) : -1;
            master.driver_melee = scene.driver_melee; master.driver_distance = scene.driver_distance;
            master.skills = pet.skill_list;
            for (const auto& listed : pet.skill_list)
                if (const auto* row = game_data->skills.get(listed.id)) {
                    const auto missile = game_data->missiles.find(row->srvmissilea);
                    static constexpr std::array<int, 7> kEType{ 0, 1, 2, 4, 5, 3, 6 };   // d2d's etype (-1 none, fire, light, cold, poison, magic, stun) as EType
                    master.rows[listed.id] = { .aitype = row->aitype, .bonus = row->aibonus, .reqlevel = row->reqlevel,
                                               .etype = kEType[std::size_t(std::clamp(row->etype + 1, 0, 6))],
                                               .state = row->aurastate.empty() ? 0 : 1000 + row->id, .state2 = row->auratarget.empty() ? 0 : 2000 + row->id,
                                               .progressive = row->progressive,
                                               .srvmissile = row->srvmissile.empty() ? -1 : 0, .missile = row->srvmissilea.empty() ? -1 : 0,
                                               .missile_range = missile == game_data->missiles.end() ? -1 : missile->second.range,
                                               .repeat = row->srvdofunc == ServerDoFunction::kBreath };
                }
            for (std::size_t k = 1; k < units.size(); ++k)                  // a monster in a skill's auratargetstate: its curse or cry's
                if (monster_of[k] >= 0 && !player_of(monster_of[k]))
                    for (const auto& effect : monsters[std::size_t(monster_of[k])].curse_and_states())
                        if (const auto* effect_skill = game_data->skills.get(effect.skill); effect_skill && !effect_skill->auratarget.empty() && now_ms < effect.until)
                            for (const auto& [id, row] : master.rows)
                                if (const auto* listed_row = game_data->skills.get(id); row.state2 > 0 && listed_row && listed_row->auratarget == effect_skill->auratarget) units[k].states.push_back(row.state2);
            for (const auto& buff : pet.buffs)                              // its self states' aurastates on it
                if (const auto row = master.rows.find(buff.skill); row != master.rows.end() && row->second.state > 0) units[0].states.push_back(row->second.state);
            for (const auto& held : pet.charges)                            // a charge-up's aurastate on it, its count the aurastat
                if (const auto row = master.rows.find(held.skill); row != master.rows.end() && row->second.state > 0) {
                    units[0].states.push_back(row->second.state);
                    row->second.charges = held.count;
                }
            for (std::size_t k = 0; k < 3; ++k) { master.fixed[k] = type_info.diff[k].aip[0]; master.fixed[k + 3] = type_info.diff[k].aip[1]; }
            master.aip3 = per_difficulty.aip[2];
            master.scan = d2d::rules::shadow_scan(units, 0, owner_index);
            master.life = monster.life_pct();
            master.left = pet.left_skill >= 0;
            master.town = town;
            master.charged = !pet.charges.empty();                         // FUN_0063a2b0: a progressive_* state on it
            d2d::rules::PetAct out;
            const auto aim = [&](int target) {
                index[3] = target >= 0 ? monster_of[std::size_t(target)] : -1;
                return index[3] >= 0 ? PetUnit::foe : PetUnit::none;
            };
            struct MasterWorld {
                std::function<bool(int, bool)> decide;
                std::function<bool(int, int, int)> skill;
                std::function<bool(int)> approach;
                std::function<bool(int, int)> away;
                std::function<void(int)> run, set_left, stand;
            } master_world;   // assigned one by one: MSVC can't take these lambdas in a braced init (C2011)
            master_world.decide = [&](int foe, bool melee) {
                const bool took = world.decide(foe >= 0 ? PetUnit::foe : PetUnit::none, melee, false, 6);
                if (took) out = world.followed();
                return took;
            };
            master_world.skill = [&](int mode, int id, int target) {
                out = { .kind = d2d::rules::PetAct::Kind::skill, .unit = aim(target), .skill = id, .mode = mode };
                return true;
            };
            master_world.approach = [&](int target) {                                               // FUN_005ded00(target, 4): a walk at it
                if (aim(target) == PetUnit::none) return false;
                const d2d::rules::MercMove move{ .unit = int(PetUnit::foe) };
                if (!move_pet(move)) return false;
                out = { .kind = d2d::rules::PetAct::Kind::chase, .move = move, .unit = PetUnit::foe };
                return true;
            };
            master_world.away = [&](int x, int y) {                                             // FUN_005df140: 8 away, path type 0xf
                const d2d::rules::MercMove move{ .x = x, .y = y, .type = 0xf, .steps = 8 };
                if (!move_pet(move)) return false;
                out = { .kind = d2d::rules::PetAct::Kind::moved, .move = move };
                return true;
            };
            master_world.run = [&](int) {                                                      // FUN_005ded20: a run at the owner
                const d2d::rules::MercMove move{ .mode = d2d::rules::kMonsterRun, .unit = int(PetUnit::owner) };
                if (move_pet(move)) out = { .kind = d2d::rules::PetAct::Kind::chase, .move = move, .unit = PetUnit::owner };
            };
            master_world.set_left = [&](int id) { pet.left_skill = id; };
            master_world.stand = [&](int frames) { out = { .kind = d2d::rules::PetAct::Kind::stand, .frames = frames }; };
            d2d::rules::shadow_master_think(master, monster.seed, pet.ctrl, master_world);
            return out;
        };
        if (ai_name == "ShadowMaster") brain.act = master_think();
        else if (ai_name == "ShadowWarrior") d2d::rules::shadow_warrior_think(brain);
        else if (ai_name == "Hydra") d2d::rules::hydra_think(brain);
        else if (ai_name == "AssassinSentry") d2d::rules::sentry_think(brain);
        else if (ai_name == "DeathSentry") d2d::rules::death_sentry_think(brain);
        else if (ai_name == "Raven") d2d::rules::raven_think(brain);
        // DruidWolf's think (FUN_005ed710) by class: 0x1a4 the Spirit Wolf's, else Fenris's.
        else if (ai_name == "DruidWolf" && monster.npc.hc_idx == 0x1a4) d2d::rules::spirit_wolf_think(brain);
        else if (ai_name == "DruidWolf") d2d::rules::fenris_think(brain);
        else if (ai_name == "Totem") d2d::rules::totem_think(brain);
        else if (ai_name == "Vines") d2d::rules::poison_creeper_think(brain);
        else if (ai_name == "CycleOfLife") d2d::rules::cycle_vine_think(brain);
        else if (ai_name == "BladeCreeper") {
            const bool unmade = pet.ctrl[2] == 0;
            d2d::rules::blade_sentinel_think(brain);
            if (unmade && pet.ctrl[2] != 0) pet_blade(pet, now_ms);         // its missile, once (+0x1c)
        }
        else d2d::rules::druid_bear_think(brain);
        const auto& act = brain.act;
        monster.force_sight = act.unreachable;
        using Kind = d2d::rules::PetAct::Kind;
        const int aidel = per_difficulty.aidel > 0 ? per_difficulty.aidel : 15;
        const auto target_of_unit = [&](PetUnit which) { return which == PetUnit::none ? -1 : index[std::size_t(which)]; };
        switch (act.kind) {
        case Kind::moved:
        case Kind::chase: {
            set_mode(*game_data, monster, act.move.mode == d2d::rules::kMonsterRun ? "RN" : "WL", now_ms);
            if (act.kind != Kind::chase) unit.path = route;
            unit.walking = true;
            if (act.kind == Kind::moved) { unit.goal_x = centre(act.move.x); unit.goal_y = centre(act.move.y); unit.budget = 0x14; unit.path_points = int(route.size()); unit.to_unit = false; }
            monster.move_pct = act.move.pct;
            pet.chase = act.kind == Kind::chase && chased >= 0;
            pet.target = pet.chase && !player_of(chased) ? chased : -1;
            pet.target_hero = pet.chase && player_of(chased) ? player_of(chased)->id : -1;
            pet.to_owner = act.kind == Kind::chase && act.move.unit == int(PetUnit::owner);
            break;
        }
        case Kind::swing:
        case Kind::skill:
        case Kind::seq: {
            const int target = target_of_unit(act.unit);
            pet.target = target >= 0 && !player_of(target) ? target : -1;
            pet.target_hero = target >= 0 && player_of(target) ? player_of(target)->id : -1;
            pet.cast = act.kind == Kind::swing ? -1 : act.skill;
            pet.cast_x = centre(act.x); pet.cast_y = centre(act.y);
            if (target >= 0) turn_to(unit, spot_of(target).x.subtile(), spot_of(target).y.subtile());
            unit.path.clear(); unit.walking = false;
            const std::string_view mode = act.kind == Kind::skill && act.mode < 16 && game_data->npc_timing(monster.npc, kMonsterModes[std::size_t(act.mode)]).directions
                                              ? kMonsterModes[std::size_t(act.mode)] : "A1";
            monster.next_act = now_ms + std::uint32_t(std::max(act.frames, 0)) * 40;
            if (const auto* started = game_data->skills.get(pet.cast)) {       // its castoverlay (FUN_004c6140)
                start_cast_overlay(*started, false, monster.one_shots, now_ms);
                light_monster_cast(monster, *started);
                if (level) monster_start_shows({ *game_data, *level, pending, now_ms }, *started, { unit.x, unit.y, act.x, act.y, pet.level, unit.facing.now });
            }
            if (!game_data->npc_timing(monster.npc, mode).directions) {   // no frames for it (a trap): at once
                if (pet.cast >= 0) { unit.cast_light = 0; pet_cast(pet, now_ms, crowd); }
                pet.cast = -1;
                monster.next_act = std::max(monster.next_act, now_ms + 40);
                break;
            }
            set_mode(*game_data, monster, mode, now_ms);
            monster.struck = false;
            if (act.kind != Kind::swing && pet.mirror) shadow_sequence(pet, now_ms);   // FUN_00663310: the slot's sequence, however the AI asked
            break;
        }
        case Kind::die:
            monster.hit_points = 0;
            set_mode(*game_data, monster, "DT", now_ms);
            break;
        case Kind::teleport:                                        // mode 3: put already (World::teleport_to), stand 5
            unit.path.clear(); unit.walking = false;
            monster.next_act = now_ms + 5 * 40;
            break;
        case Kind::stand:
            monster.next_act = now_ms + std::uint32_t(std::max(act.frames, 1)) * 40;
            break;
        case Kind::failed:
            monster.next_act = now_ms + std::uint32_t(aidel) * 40;
            break;
        }
    }

// A traced pet's skill on its attack mode's action frame (pet.cast at
// pet.target or its spot): a trap's or the Hydra's shot, the Death
// Sentry's corpse blast, Poison Creeper's poison, the cycle vines eating a
// corpse (their skill's Param5 % of the owner's max life / mana), a wolf's
// Teleport, Fenris Rage (do 137), the Grizzly's Maul (a blow).
// The cycle vines' cast (start 63, FUN_005d2a10: CorpseCycler, VineCycler,
// their monster skills): at a corpse without state 0x76 (not searched), the
// state on, then the skill's srvmissilea (the recycler delays) from the
// owner at the corpse (FUN_0059fa30), at the cast's level; its do heals
// (missile_tick, missile do 29 / 33).
// Vine Attack (do 130): its plague vines from the target's spot, laying a
// trail every Param1 frames (missile do 26) that poisons who stands in it.
// Its client draws the vines: the delay's client do 51 (missiles_update).
// Blade Shield's strike (do 54, a periodic skill every perdelay frames:
// FUN_005d7e10 -> FUN_005d7ce0 -> FUN_0056b7e0, each unit by FUN_005d7c40):
// skipped in town (FUN_0061ab00) without rolling caster->seed; radius is
// prgcalc1 (FUN_005d3da0) or aurarange when 0; one FUN_0056e170 physical roll
// on caster->seed before FUN_0056b7e0 checks radius <= 0, integer-subtile
// area_reach, and aurafilter (defaulting 0 to 0x583; Blade Shield's 0x8383
// enforces kEnemies, kClearLine, kNotInTown, kUnitFlag4); each struck unit
// takes a copy of that record plus weapon SrcDam (32 / 128) and HitClass (3).
auto Fight::blade_shield(const d2d::rules::Skill& skill, int lvl, float x, float y, const d2d::rules::Fighter& fighter, bool by_player, int striker, d2d::rules::Rng& seed,
                         std::uint32_t now_ms) -> void {
        if (in_town(level)) return;
        const auto env = calc_env();
        int radius = d2d::rules::eval_calc(game_data->skills, skill.prgcalc[0], env, skill.id, lvl);
        if (radius == 0) radius = calc(skill, skill.aurarange, lvl);
        const int skill_lo = d2d::rules::skill_phys(game_data->skills, skill, env, lvl, false);
        const int skill_hi = d2d::rules::skill_phys(game_data->skills, skill, env, lvl, true);
        const int skill_roll = skill_lo + seed(skill_hi - skill_lo);
        if (radius <= 0) return;
        d2d::rules::Swing swing;
        swing.sure_hit = (skill.result_flags & 1) != 0;
        if (!swing.sure_hit) swing.ar_pct = d2d::rules::skill_tohit(game_data->skills, skill, env, lvl);
        // 0x56e6f0: the pulse's roll: none with bit 0, the flags kept on a hit.
        swing.knockback = (skill.result_flags & 8) != 0;
        swing.hit_class = skill.hit_class;
        swing.srcdam = skill.srcdam;
        swing.skill_lo = swing.skill_hi = skill_roll;
        const std::uint32_t filter = skill.aura_filter != 0 ? skill.aura_filter : 0x583u;
        const int origin_x = int(std::floor(x * 5)), origin_y = int(std::floor(y * 5));
        for (std::size_t j = 0; j < monsters.size(); ++j)
            if (d2d::rules::area_reach(monsters[j].unit.x.subtile() - origin_x, monsters[j].unit.y.subtile() - origin_y, radius)
                && filter_takes(filter, monsters[j], x, y, monsters[j].align == 2))
                land(j, d2d::rules::player_blow(fighter, target_of(j, true, now_ms), int(actor->character.stats.get(d2d::d2s::kLevel)), seed, swing, nullptr, &monsters[j].seed), by_player, now_ms, striker);
    }

// A pet's stats 93, 105, 99, 68 and 69 are its unit's whole: what it was made with and its buffs' and curse's
// (FUN_00625480 sums the lists), as FUN_00623f50 reads them for its rate.
auto Fight::pet_speeds(Pet& pet) -> void {
        using namespace d2d::d2s;
        auto& monster = pet.monster;
        monster.props.ias = pet.made_props.ias + pet_buff_stat(pet, kFasterAttackRate);
        monster.props.fcr = pet.made_props.fcr + pet_buff_stat(pet, kFasterCastRate);
        monster.props.fhr = pet.made_props.fhr + pet_buff_stat(pet, kFasterGetHitRate);
        monster.attack_pct = pet.made_attack_rate + pet_buff_stat(pet, kAttackRate);
        monster.anim_pct = pet_buff_stat(pet, kOtherAnimRate);
    }

auto Fight::add_pet_fire(Pet& pet, d2d::rules::Blow& blow, int resistance) -> void {
        if (pet.mirror || !blow.hit) return;                       // a Shadow's is in its fighter (shadow_fighter)
        if (const auto [fire_lo, fire_hi] = pet_fire(pet); fire_hi > 0) blow.damage += d2d::rules::resisted(pet.monster.seed.range(fire_lo, fire_hi), resistance);
    }

auto Fight::pet_fire(const Pet& pet) -> std::pair<int, int> {
        const int low = pet.fire_lo + pet_buff_stat(pet, d2d::d2s::kFireMinDamage);
        return { low, std::max(pet.fire_hi + pet_buff_stat(pet, d2d::d2s::kFireMaxDamage), low) };
    }

// What a pet's states give it (a Shadow's own, Enchant): their aurastats at their levels,
// summed again as one starts or ends.
auto Fight::pet_buffs(Pet& pet) -> void {
        pet.buff_stats.clear();
        const auto env = calc_env();
        auto add = [&](const SelfState& buff) {
            const auto* skill = game_data->skills.get(buff.skill);
            const int lvl = buff.level;
            if (!skill) return;
            if (skill->srvdofunc == ServerDoFunction::kCloakOfShadows) {
                for (std::size_t k = 0; k < skill->passive_stat.size(); ++k) {
                    if (skill->passive_stat[k] < 0) continue;
                    const int val = d2d::rules::eval_calc(game_data->skills, skill->passive_calc[k], env, skill->id, lvl);
                    if (k > 0 && val == 0) continue;
                    pet.buff_stats[skill->passive_stat[k]] += val;
                }
                return;
            }
            for (std::size_t k = 0; k < skill->aurastat.size(); ++k)
                if (skill->aurastat[k] >= 0) pet.buff_stats[skill->aurastat[k]] += state_stat(*skill, buff, k, env);
        };
        for (const auto& buff : pet.buffs) add(buff);
        for (const auto& [id, value] : curse_stats(pet.curse, env)) if (id >= 0) pet.buff_stats[id] += value;
        for (const auto& [id, value] : holy_freeze_stats(pet.holy_freeze, pet.monster)) pet.buff_stats[id] += value;   // a boss's list (monster_auras)
        // Battle Orders' maxhp percent on its life, as the player's (bo_life).
        auto& stats = pet.monster.stats;
        const int want = int(std::int64_t(stats.hit_points - pet.bo_life) * pet_buff_stat(pet, d2d::d2s::kMaxLifePercent) / 100);
        stats.hit_points += want - pet.bo_life;
        pet.monster.hit_points = std::min(pet.monster.hit_points + std::max(want - pet.bo_life, 0), stats.hit_points);
        pet.bo_life = want;
    }

// FUN_00647280 on a Shadow: a skill it has takes the new level; else it
// joins the list's tail with its monanim mode and kind (FUN_00647110).
auto Fight::shadow_give(Pet& pet, int skill, int lvl) const -> void {
        const auto* row = game_data->skills.get(skill);
        if (!row) return;
        if (const auto found = std::ranges::find(pet.skill_list, skill, &d2d::rules::ShadowListed::id); found != pet.skill_list.end()) { found->level = lvl; return; }
        pet.skill_list.push_back({ .id = skill, .level = lvl, .kind = skill_kind(*row, missile_weapon(*game_data, game_data->look_of(pet.gear))), .mode = monster_mode(row->monanim) });
    }

// A Shadow's Dragon Flight (its think's SQ, mode 0xe): FUN_00663310 finds a
// monster's frames by its MonStats slot for the skill (FUN_00643d00: Sk5mode
// seq_swdragonflight, FUN_00659e30), events on rows 9 and 14 as the
// player's. It steps at the SQ rate (FUN_00623f50: mode_rate) and ends
// past its last row (FUN_00621260: the rows x 256). The drawn mode is its
// first row's (SC), as the merc's.
auto Fight::shadow_sequence(Pet& pet, std::uint32_t now_ms) -> void {
        pet.seq = nullptr;
        const auto* skill = game_data->skills.get(pet.cast);
        if (!skill || skill->srvdofunc != ServerDoFunction::kDragonFlight || pet.monster.type < 0 || std::size_t(pet.monster.type) >= game_data->monsters.types.size()) return;
        const auto& type_info = game_data->monsters.types[std::size_t(pet.monster.type)];
        for (std::size_t slot = 0; slot < type_info.skill.size() && !pet.seq; ++slot)
            if (const auto* slot_skill = skill_named(type_info.skill[slot]); slot_skill && slot_skill->id == skill->id)
                if (const auto found = game_data->mon_seqs.find(type_info.sk_mode[slot]); found != game_data->mon_seqs.end() && !found->second.empty()) pet.seq = &found->second;
        if (!pet.seq) return;
        auto as_cast = pet.monster;
        as_cast.skill = skill->id;
        pet.seq_rate = std::max(mode_rate(*game_data, as_cast, "SQ"), 1);
        pet.seq_done = 0;
        auto& monster = pet.monster;
        if (const std::string_view first = pet.seq->front().mode; game_data->npc_timing(monster.npc, first).directions) set_mode(*game_data, monster, first, now_ms);
        const auto ticks = (std::int64_t(pet.seq->size()) * 256 + pet.seq_rate - 1) / pet.seq_rate;
        monster.mode_until = now_ms + std::uint32_t(ticks) * 40;
    }

// A Shadow's skill on its action frame, at its level on the Shadow: Attack
// and the claws and kicks as its own gear's blow (shadow_gear_fighter) with
// the skill's swing; a missile skill fired from it (Blade Fury, Fire Blast,
// Shock Web, ...); Psychic Hammer and Mind Blast at its target.
// Dragon Flight puts it beside the target and kicks. Charge-ups charge it,
// finishers release them, as the player's.
// Its self states, traps and Blade Sentinel as the player's.
// Dragon Flight plays its sequence (shadow_sequence): an event does the
// flight (dragon_part 1) or the kick (2), as the player's.
auto Fight::shadow_cast(Pet& pet, std::uint32_t now_ms, const Crowd& crowd, int dragon_part) -> void {
        auto& monster = pet.monster;
        const auto* skill = game_data->skills.get(pet.cast);
        if (!skill) return;
        const auto listed = std::ranges::find(pet.skill_list, skill->id, &d2d::rules::ShadowListed::id);
        const int lvl = std::max(listed == pet.skill_list.end() ? 1 : listed->level, 1);
        auto own_env = calc_env();
        own_env.monster_level = std::max(pet.monster.stats.level, 1);   // a kick's base is the Shadow's own (skill_phys)
        const int target = pet.target >= 0 && monsters[std::size_t(pet.target)].alive() ? pet.target : -1;
        Hero* const struck = pet.target_hero >= 0 ? hero_of(pet.target_hero) : nullptr;
        const bool at_player = struck && may_strike(*struck);           // a hostile player: its missiles and spots at them
        const auto& foe = target >= 0 ? monsters[std::size_t(target)].unit : at_player ? struck->player : monster.unit;
        const Caster caster{ monster.unit.x, monster.unit.y, lvl, target, foe.x, foe.y, false, true, monster.id };
        // FUN_005a75c0 -> FUN_0056faf0 -> FUN_0056f640: a lineofsight row (the sentries, Psychic Hammer) needs the line to its point.
        if (!start_sight_open(*skill, foe.x, foe.y, std::pair{ float(monster.unit.x), float(monster.unit.y) })) return;
        // Its self states (do 18 Burst of Speed / Fade / Venom, 47 Cloak of
        // Shadows, 54 Blade Shield): auralen frames on it; Cloak blinds the
        // monsters within its aurarange (their cry, as the player's).
        if (skill->srvdofunc == ServerDoFunction::kSelfState || skill->srvdofunc == ServerDoFunction::kCloakOfShadows || skill->srvdofunc == ServerDoFunction::kBladeShield) {
            if (skill->srvdofunc == ServerDoFunction::kCloakOfShadows) {
                const bool active = std::ranges::any_of(pet.buffs, [&](const SelfState& buff) {
                    const auto* row = game_data->skills.get(buff.skill);
                    return now_ms < buff.until
                        && (skill->aurastate.empty() ? buff.skill == skill->id : (row && row->aurastate == skill->aurastate));
                });
                if (active) return;
            }
            const int len = calc(*skill, skill->auralen, lvl);
            const std::uint32_t until = len > 0 ? now_ms + std::uint32_t(len) * 40 : ~0u;
            std::erase_if(pet.buffs, [&](const SelfState& buff) { return buff.skill == skill->id; });
            pet.buffs.push_back({ skill->id, lvl, until });
            pet_buffs(pet);
            if (skill->aurastate == "cloak_of_shadows") cloaks.push_back(len);   // on the Shadow: the client's dip all the same (FUN_004d87e0)
            if (skill->srvdofunc == ServerDoFunction::kCloakOfShadows) {
                const int radius = calc(*skill, skill->aurarange, lvl);
                const int origin_x = monster.unit.x.subtile(), origin_y = monster.unit.y.subtile();
                for (auto& other : monsters)
                    if (radius > 0 && other.alive()
                        && d2d::rules::area_reach(other.unit.x.subtile() - origin_x, other.unit.y.subtile() - origin_y, radius)
                        && filter_takes(skill->aura_filter, other, monster.unit.x, monster.unit.y, other.align == 2))
                        cloak(*game_data, other, skill->id, lvl, until, now_ms);
            }
            return;
        }
        // Its traps and Blade Sentinel (do 45 / 44): laid at its target (else
        // where it stands) once the pets have had their turns.
        if (skill->srvdofunc == ServerDoFunction::kTrap || skill->srvdofunc == ServerDoFunction::kBladeSentinel) {
            actor->pet_summons.push_back({ skill->id, lvl, foe.x, foe.y, monster.unit.x, monster.unit.y, monster.stats.level });
            return;
        }
        // Its missile skills fire (fire spends no ammo); Attack's arrow is skill_missile's (weapon_missile).
        // Attack shoots only with a bow or crossbow in its own hands (FUN_00645460 -> FUN_0064f460 on its inventory).
        if (missile_skill(*skill) && (skill->srvdofunc != ServerDoFunction::kAttack || missile_weapon(*game_data, game_data->look_of(pet.gear)))) {
            fire(*skill, now_ms, caster);
            return;
        }
        if (skill->srvdofunc == ServerDoFunction::kPsychicHammer || skill->srvdofunc == ServerDoFunction::kMindBlast) { spot(*skill, now_ms, caster); return; }
        std::erase_if(pet.charges, [&](const Charge& charge) { return now_ms >= charge.until; });
        if (at_player) {
            // Its skill at a player as at a monster (below; a player's at a player: hit_player): Dragon Flight puts it
            // beside them and kicks with its charges, a swing takes its skill's own (Talon's last kick on calc4, a
            // player's column), a finisher its charges; a hit charges up or releases them at the player's spot.
            if (skill->srvdofunc == ServerDoFunction::kDragonFlight && (dragon_part & 1)) {
                if (in_town(level)) return;
                auto& unit = pet.monster.unit;
                put_near(*level, crowd, unit, struck->player.x, struck->player.y);
                unit.path.clear(); unit.walking = false;
                if (!(dragon_part & 2)) return;
            }
            if (skill->id != 0 && skill->srvdofunc != ServerDoFunction::kDragonFlight && skill_kind(*skill, missile_weapon(*game_data, game_data->look_of(pet.gear))) != 1) return;
            if (std::hypot(foe.x - monster.unit.x, foe.y - monster.unit.y) > kMeleeReach + 0.3f) return;
            const bool flight = skill->srvdofunc == ServerDoFunction::kDragonFlight;
            auto swing = skill->id == 0 ? d2d::rules::Swing{} : skill_swing(*skill, lvl, own_env, false);
            if (skill->srvdofunc == ServerDoFunction::kDragonTalon)
                swing.knockback = d2d::rules::knockback_roll(calc(*skill, skill->calc[std::size_t(d2d::rules::knockback_calc(true, false, false))], lvl), monster.seed);
            auto fighter = shadow_blow_fighter(pet, flight || swing.kick);
            const bool finishing = flight || finisher(skill);
            if (finishing) add_charges(pet.charges, fighter, swing, false);
            const auto blow = d2d::rules::player_blow(fighter, player_struck(*struck), monster.stats.level, monster.seed, swing, nullptr, &struck->seed);
            pet_hits_player(pet, *struck, blow, now_ms, true);
            if (blow.hit && skill->srvstfunc == ServerStartFunction::kChargeUp) charge(pet.charges, *skill, lvl, now_ms, unit_key(kSoundOnMonster, pet.monster.id), pet.monster.unit.x, pet.monster.unit.y);
            if ((flight || blow.hit) && finishing) release(pet.charges, struck->player.x, struck->player.y, now_ms, false, pet.monster.seed);
            return;
        }
        if (skill->srvdofunc == ServerDoFunction::kDragonFlight) {   // do 52: beside the target, or the kick (as the owner's)
            // The flight while the target exists (FUN_00553490 drops only a freed unit), a corpse too; the kick at a live one.
            const int there = pet.target >= 0 && !monsters[std::size_t(pet.target)].gone ? pet.target : -1;
            if ((dragon_part & 1) && there >= 0) {
                if (in_town(level)) return;
                auto& unit = pet.monster.unit;
                const auto& beside = monsters[std::size_t(there)].unit;
                put_near(*level, crowd, unit, beside.x, beside.y);
                unit.path.clear(); unit.walking = false;
            }
            if (!(dragon_part & 2) || target < 0) return;
            auto fighter = shadow_blow_fighter(pet, true);
            auto swing = skill_swing(*skill, lvl, own_env, false);
            add_charges(pet.charges, fighter, swing, false);
            const auto target_view = target_of(std::size_t(target));
            auto blow = d2d::rules::player_blow(fighter, target_view, monster.stats.level, monster.seed, swing, nullptr, &monsters[std::size_t(target)].seed);
            const auto frozen = freeze_on(std::size_t(target), target_view, blow, swing.freeze_len);
            pet_strike(pet, std::size_t(target), blow, now_ms);
            stand(std::size_t(target), frozen, now_ms);
            release(pet.charges, std::size_t(target), now_ms, false, pet.monster.seed);
            return;
        }
        if (target < 0 || (skill->id != 0 && skill_kind(*skill, missile_weapon(*game_data, game_data->look_of(pet.gear))) != 1)) return;
        if (std::hypot(foe.x - monster.unit.x, foe.y - monster.unit.y) > kMeleeReach + 0.3f) return;
        // As the player's hit: a charge-up's hit adds a charge, a finisher
        // takes the charges' bonus and releases them on a hit.
        auto swing = skill->id == 0 ? d2d::rules::Swing{} : skill_swing(*skill, lvl, own_env, false);
        // A shadow's Talon kicks once here, so as the last (FUN_005d5a30): its knockback on its own seed.
        if (skill->srvdofunc == ServerDoFunction::kDragonTalon) swing.knockback = knockback_on(*skill, lvl, std::size_t(target), true, monster.seed);
        auto fighter = shadow_blow_fighter(pet, swing.kick);
        const bool finishing = finisher(skill);
        if (finishing) add_charges(pet.charges, fighter, swing, false);
        const auto target_view = target_of(std::size_t(target));
        auto blow = d2d::rules::player_blow(fighter, target_view, monster.stats.level, monster.seed, swing, nullptr, &monsters[std::size_t(target)].seed);
        const auto frozen = freeze_on(std::size_t(target), target_view, blow, swing.freeze_len);
        pet_strike(pet, std::size_t(target), blow, now_ms);
        stand(std::size_t(target), frozen, now_ms);
        if (blow.hit && skill->srvstfunc == ServerStartFunction::kChargeUp) charge(pet.charges, *skill, lvl, now_ms, unit_key(kSoundOnMonster, pet.monster.id), pet.monster.unit.x, pet.monster.unit.y);
        if (blow.hit && finishing) release(pet.charges, std::size_t(target), now_ms, false, pet.monster.seed);
    }

// Poison Creeper's Vine Attack at a spot (cells). Do 130 (FUN_005d1cd0): calc1 at least 1, then FUN_005d1c30:
// that many of its srvmissilea (plague vines) from the target's spot (flags 3), the k-th heading (0, 1), (0, -1),
// (1, 0), (-1, 0) by k & 3 (0x6e3254 / 0x6e3264), each wandering by k (FUN_005c9290, as Charged Bolt).
auto Fight::vine_attack(Pet& pet, const d2d::rules::Skill& pet_skill, const d2d::rules::Skill& skill, float at_x, float at_y, std::uint32_t now_ms) -> void {
        const auto vines = game_data->missiles.find(skill.srvmissilea);
        int cast_level = 1;
        for (const auto& [given_id, given_level] : d2d::rules::summon_skill_levels(game_data->skills, pet_skill, calc_env(), pet.level))
            if (given_id == skill.id) cast_level = given_level;
        const int count = calc(skill, skill.calc[0], cast_level);
        if (vines == game_data->missiles.end() || count < 1) return;
        static constexpr int kHeadX[4] = { 0, 0, 1, -1 }, kHeadY[4] = { 1, -1, 0, 0 };
        casting_unit = pet.monster.id;
        for (int k = 0; k < count; ++k)
            launch(vines->second, skill, cast_level, at_x, at_y, float(kHeadX[k & 3]), float(kHeadY[k & 3]), vines->second.range, now_ms).bolt = k;
        casting_unit = -1;
    }

auto Fight::pet_cast(Pet& pet, std::uint32_t now_ms, const Crowd& crowd) -> void {
        if (pet.mirror) { shadow_cast(pet, now_ms, crowd); return; }
        auto& monster = pet.monster;
        const auto* skill = game_data->skills.get(pet.cast);
        const int target = pet.target;
        const bool alive = target >= 0 && monsters[std::size_t(target)].alive();
        if (!skill) return;
        if (skill->name.starts_with("Teleport")) { put_near(*level, crowd, monster.unit, pet.cast_x, pet.cast_y); return; }   // "Teleport 2": a wolf to its owner
        if (pet.target_hero >= 0) {                                    // at a hostile player: as at a live monster
            Hero* const struck = hero_of(pet.target_hero);
            if (!struck || !may_strike(*struck)) return;
            const float at_x = struck->player.x, at_y = struck->player.y;
            if (pet.shot_skill >= 0 && skill->srvdofunc != ServerDoFunction::kCorpseExplosion) { trap_fire_at(pet, at_x, at_y, now_ms); return; }
            if (pet.ranged >= 0) {
                if (const auto* missile_info = pet_missile(*game_data->skills.get(pet.ranged), pet.variant)) pet_shoot(pet, *missile_info, at_x, at_y, now_ms);
                return;
            }
            const auto* pet_skill = game_data->skills.get(pet.skill);
            if (pet_skill && pet_skill->srvdofunc == ServerDoFunction::kVine) {
                if (skill->srvdofunc == ServerDoFunction::kVineAttack) vine_attack(pet, *pet_skill, *skill, at_x, at_y, now_ms);
                return;                                                // the cycle vines eat corpses only
            }
            if (skill->srvdofunc == ServerDoFunction::kCorpseExplosion || skill->srvdofunc == ServerDoFunction::kFenrisRage) return;   // a corpse's
            pet_attack_player(pet, *struck, now_ms);                   // a blow (the Grizzly's Maul)
            return;
        }
        if (pet.shot_skill >= 0 && alive && skill->srvdofunc != ServerDoFunction::kCorpseExplosion) { trap_fire(pet, std::size_t(target), now_ms); return; }
        if (pet.ranged >= 0 && alive) {
            const auto* missile_info = pet_missile(*game_data->skills.get(pet.ranged), pet.variant);
            if (!missile_info) return;
            const auto& foe = monsters[std::size_t(target)];
            pet_shoot(pet, *missile_info, foe.unit.x, foe.unit.y, now_ms);
            return;
        }
        if (target < 0) return;
        if (const auto* pet_skill = game_data->skills.get(pet.skill); skill->srvdofunc == ServerDoFunction::kCorpseExplosion || (pet_skill && pet_skill->name == "Death Sentry" && !alive)) {
            if (pet_skill)
                for (std::size_t k = 0; k < 5; ++k)
                    // 0x4f0c20: the client's start.
                    if (const auto* bone_skill = skill_named(pet_skill->sumskill[k]); bone_skill && bone_skill->srvdofunc == ServerDoFunction::kCorpseExplosion && !monsters[std::size_t(target)].corpse_used) {
                        corpse_blast(*bone_skill, pet.shot_level, std::size_t(target), pet.monster.stats.level, 0, now_ms);
                        // Its client do, cltdofunc 78 (FUN_004f0cd0): the prgsound on the cltmissilea (+0xea) it makes
                        // (FUN_004cdb40: corpseexplosion, which d2d doesn't draw), at the corpse; skipped if cltmissilea is absent.
                        if (bone_skill->clt_do_func == 78 && game_data->missiles.contains(bone_skill->clt_missile_abc[0]))
                            cues.cue_on(0, bone_skill->prg_sound, now_ms, monsters[std::size_t(target)].unit.x, monsters[std::size_t(target)].unit.y);
                        break;
                    }
            return;
        }
        if (const auto* pet_skill = game_data->skills.get(pet.skill); pet_skill && pet_skill->srvdofunc == ServerDoFunction::kVine) {
            using namespace d2d::d2s;
            if (skill->srvdofunc == ServerDoFunction::kVineAttack && alive) {   // Poison Creeper's Vine Attack
                vine_attack(pet, *pet_skill, *skill, monsters[std::size_t(target)].unit.x, monsters[std::size_t(target)].unit.y, now_ms);
            } else if (!alive && !monsters[std::size_t(target)].corpse_used && skill->srvstfunc == ServerStartFunction::kCorpseCycler) {   // Carrion Vine / Solar Creeper
                const auto recycler = game_data->missiles.find(skill->srvmissilea);
                if (recycler == game_data->missiles.end()) return;
                monsters[std::size_t(target)].corpse_used = true;
                int cast_level = 1;                                    // its level on the vine: the summon's sumsk calc
                for (const auto& [given_id, given_level] : d2d::rules::summon_skill_levels(game_data->skills, *pet_skill, calc_env(), pet.level))
                    if (given_id == skill->id) cast_level = given_level;
                const auto& corpse = monsters[std::size_t(target)].unit;
                launch(recycler->second, *skill, cast_level, corpse.x, corpse.y, 0, 0, recycler->second.range, now_ms);
                // Its client do 51 hides the corpse with the explosion at age CltParam2 (FUN_004d5dd0, 0x4d5f02), 0 on the next frame.
                if (recycler->second.clt_do == 51 && recycler->second.clt_sub2_info)
                    monsters[std::size_t(target)].corpse_hide_at = now_ms + std::uint32_t(std::max(recycler->second.clt_params[1], 0) + 1) * 40;
            }
            return;
        }
        // Fenris Rage (do 137, FUN_005d26f0): a corpse it may raise (FUN_00645590:
        // DD, not used) is used up (state 0x68), and the skill's aurastate goes on
        // Fenris (FUN_00570590): fenris_rage (0x8a) for auralen frames (par1, 500)
        // with its damagepercent (par2, 100), which pet_strike adds to its blows.
        if (skill->srvdofunc == ServerDoFunction::kFenrisRage) {
            if (target < 0 || alive || !monsters[std::size_t(target)].usable_corpse()) return;
            const auto& corpse = monsters[std::size_t(target)].unit;
            if (level) monster_do_shows({ *game_data, *level, pending, now_ms }, *skill, { monster.unit.x, monster.unit.y, corpse.x.subtile(), corpse.y.subtile(), pet.level, 0 },
                                        0, monster.unit.client_seed, quakes);
            monsters[std::size_t(target)].corpse_used = true;
            const int len = calc(*skill, skill->auralen, 1);
            std::erase_if(pet.buffs, [&](const SelfState& buff) { return buff.skill == skill->id; });
            pet.buffs.push_back({ skill->id, 1, len > 0 ? now_ms + std::uint32_t(len) * 40 : ~0u });
            pet_buffs(pet);
            return;
        }
        if (!alive) { monsters[std::size_t(target)].corpse_used = true; return; }
        if (blow_reaches(*game_data, level, monster, monsters[std::size_t(target)].unit, monsters[std::size_t(target)].type)) {
            const auto struck = target_of(std::size_t(target));
            auto blow = d2d::rules::player_blow(pet_swing(pet), struck, monster.stats.level, monster.seed, {}, nullptr, &monsters[std::size_t(target)].seed);
            add_pet_fire(pet, blow, struck.res[2]);
            pet_strike(pet, std::size_t(target), blow, now_ms);
        }
    }

}  // namespace d2d::game
