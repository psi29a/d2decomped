// SPDX-License-Identifier: GPL-3.0-or-later
// An item event's cast: the skill an item stat casts on attack, hit, kill or when struck (rules::event_cast,
// rules::get_hit_cast) going out from the player or its merc, as game.exe's FUN_005fdca0 / FUN_005fdd60 send it.

#include "fight.hpp"

#include "ai/units.hpp"
#include "character.hpp"
#include "gamedata.hpp"
#include "level.hpp"
#include "spawning.hpp"

#include <combat.hpp>
#include <item_events.hpp>
#include <monsters.hpp>
#include <rules.hpp>
#include <skills.hpp>

#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <optional>
#include <span>
#include <tuple>
#include <utility>
#include <vector>

namespace d2d::game {

using d2d::rules::ServerDoFunction;

// FUN_005fdca0 (ECX the caster, EDX the skill; level, the target unit, the flag) and FUN_005fdd60 (the same with
// x, y for the unit): nothing for a caster in state 0x36 (uninterruptable, FUN_00639df0) or with no game
// (FUN_00554010). FUN_005fda80 then needs the skill's ItemEffect (+0x16a) not 0 and settles the target by its
// ItemTarget (+0x120):
//   1 the caster itself (Enchant);
//   2 a spot rolled about the caster (FUN_005fd850, Teleport): up to 10 tries of x, y = the caster's subtile +
//     its seed's next low dword % 40 - 20, x then y, the first that FUN_0064d870 finds open; none, no cast;
//   3 a corpse (FUN_0056e390: the units within 10 subtiles of the caster's own spot in the walk's order, filter
//     FUN_0056e370, the first), none, no cast (Poison Explosion);
//   4 with no target, the unit at caster +0xa0 when caster +0xc8 has 0x20000 (FUN_00553010; Bone Spirit, Fist
//     of the Heavens): the last unit whose record landed on it (FUN_0057c6c0 -> FUN_00621d50 sets both), none before
//     one: the player's Hero::struck_by, the merc's Monster::struck_by.
// A row with +8 & 2 runs its start (FUN_0056f640) first; then FUN_0056f7f0(skill, level, 0: no cost, 1: an item,
// flag): no test that the caster has the skill; a skill not InTown stops in town; the do is srvdofunc, or
// ItemEffect over 1 with the flag; a srvmissile goes too, aimed through the target with the flag. Nothing is paid
// and no delay starts. ItemEffect 36 (FUN_005d4db0, Nova and Frost Nova) is the ring of srvmissilea (FUN_0056d400)
// centred on the target, the caster its owner (EDX at 0x5d4e53, the target the first stack word), none without
// one; 151 (FUN_005ca260, the client's own do 96 FUN_004e37c0, Chain Lightning) is do 26's bolt at the target (dx, dy = target - caster where do 26
// passes 0, 0). With flag 0 (a cast when struck, or by the struck unit) the do is srvdofunc's, so a Nova is the
// caster's own.
// ItemTarget 2's point test is FUN_0064d870 with the caster's pattern (FUN_00649180) and its path's mask
// (FUN_00648c10): the grid by Level::unit_blocked (a player's plus and 0x1c09), the units' footprints by the
// frame's Crowd, the caster's own not lifted (it isn't moving).
// 0x5fd9c0: 3's.
// 0x5fda10: 4's.
// The two +8 & 2 rows' starts, past FUN_0056f640's line of sight: Hydra's (srvstfunc 14, FUN_005c9220) wants the
// caster in a room and the point (FUN_0056d2c0) in it or its near list, not a town's; Bone Prison's (19,
// LAB_005c3270) wants a target unit (FUN_00553540; FUN_00648ad0's point clears it) in a room that isn't a town's.
// ponytail: the helpers' packets (0x99 / 0x9a: ItemCltEffect on a joined client) aren't sent. The merc casts its
// missiles, curses (Caster's spot kinds) and self states only, Energy Shield not among them.
auto Fight::item_cast(const ItemCast& cast, std::uint32_t now_ms) -> bool {
        const auto* skill = cast.skill > 0 ? game_data->skills.get(cast.skill) : nullptr;
        if (!skill || skill->item_effect == 0 || cast.level < 1) return false;
        if (cast.merc ? !actor->merc || (!actor->merc->alive() && !cast.dying) || actor->merc->uninterruptable() : dead() || uninterruptable()) return false;
        const float from_x = cast.merc ? float(actor->merc->unit.x) : actor->player.x;
        const float from_y = cast.merc ? float(actor->merc->unit.y) : actor->player.y;
        int target = cast.target >= 0 && std::size_t(cast.target) < monsters.size() ? cast.target : -1;
        float to_x = target >= 0 ? float(monsters[std::size_t(target)].unit.x) : from_x;
        float to_y = target >= 0 ? float(monsters[std::size_t(target)].unit.y) : from_y;
        const Hero* other_player = cast.target_player >= 0 ? hero_of(cast.target_player) : nullptr;
        std::optional<std::pair<float, float>> aim_spot = cast.spot;
        if (skill->item_target == 4 && target < 0 && !other_player && !aim_spot) {
            if (cast.merc) {
                const int last = actor->merc->struck_by;                        // a Foe::id
                if (last >= 0) target = monster_index(last);
                else if (last <= -2 && last % 2 == 0) other_player = hero_of((-2 - last) / 2);
            } else if (actor->struck_by.kind == 1) target = monster_index(actor->struck_by.id);
            else if (actor->struck_by.kind == 0) other_player = hero_of(actor->struck_by.id);
            else if (actor->struck_by.kind == 2) aim_spot = std::pair{ actor->struck_by.x, actor->struck_by.y };
            if (target >= 0) { to_x = monsters[std::size_t(target)].unit.x; to_y = monsters[std::size_t(target)].unit.y; }
        }
        if (other_player) { to_x = other_player->player.x; to_y = other_player->player.y; }
        else if (aim_spot) std::tie(to_x, to_y) = *aim_spot;
        auto& seed = cast.merc ? actor->merc->seed : actor->seed;
        switch (skill->item_target) {
            case 1: target = -1; to_x = from_x; to_y = from_y; break;
            case 2: {
                const int at_x = int(std::floor(from_x * 5)), at_y = int(std::floor(from_y * 5));
                std::optional<std::pair<int, int>> open;
                for (int tries = 0; tries < 10 && !open; ++tries) {
                    const int spot_x = int(seed.next() % 40u) - 20 + at_x;
                    const int spot_y = int(seed.next() % 40u) - 20 + at_y;
                    const float try_x = (float(spot_x) + 0.5f) / 5, try_y = (float(spot_y) + 0.5f) / 5;
                    const auto& shape = cast.merc ? actor->merc->unit.shape : actor->player.shape;
                    if (!level->unit_blocked(try_x, try_y, shape) && !(frame_crowd && frame_crowd->at(try_x, try_y, shape, nullptr)))
                        open = std::pair{ spot_x, spot_y };
                }
                if (!open) return false;
                target = -1;
                to_x = (float(open->first) + 0.5f) / 5; to_y = (float(open->second) + 0.5f) / 5;
                break;
            }
            case 3: {
                // FUN_0056e390's walk (filter 0x1002, radius 10): the caster's room's near list, each room's units
                // newest first; the first that FUN_0056e370 takes (blast_takes, whatever the skill).
                if (!level) return false;
                constexpr int kCorpseReach = 10;
                std::vector<int> rooms;
                for (const auto& [room_level, near_room] : near_rooms(*game_data, *level, from_x, from_y))
                    if (room_level == level) rooms.push_back(near_room);
                restamp();
                const int at_x = int(std::floor(from_x * 5)), at_y = int(std::floor(from_y * 5));
                std::vector<d2d::rules::RoomUnit> units;
                units.reserve(monsters.size());
                for (const auto& monster : monsters)
                    units.push_back({ room_of(*level, monster.unit.x, monster.unit.y),
                                      monster.usable_corpse() && corpse_takes(d2d::rules::ServerStartFunction::kCorpseBlast, monster)
                                          && d2d::rules::area_reach(monster.unit.x.subtile() - at_x, monster.unit.y.subtile() - at_y, kCorpseReach),
                                      monster.unit.room_stamp });
                const auto order = d2d::rules::room_order(units, rooms);
                if (order.empty()) return false;
                const int corpse = order.front();
                target = corpse;
                to_x = monsters[std::size_t(corpse)].unit.x; to_y = monsters[std::size_t(corpse)].unit.y;
                break;
            }
            default: break;
        }
        if (in_town(level) && !skill->in_town) return false;
        // A +8 & 2 row runs its start first (FUN_005fda80 0x5fdc15 -> FUN_0056f640): the line to the point.
        if (skill->item_check_start) {
            if (!start_sight_open(*skill, to_x, to_y, std::pair{ from_x, from_y })) return false;
            if (skill->srvstfunc == d2d::rules::ServerStartFunction::kHydra && level
                && !leap_point_open(*game_data, *level, from_x, from_y, int(std::floor(to_x * 5)), int(std::floor(to_y * 5)), false, &spawning))
                return false;
            if (skill->srvstfunc == d2d::rules::ServerStartFunction::kBonePrison && ((target < 0 && !other_player) || in_town(level)))
                return false;
        }
        const int effect = cast.item_flag && skill->item_effect > 1 ? skill->item_effect : 0;
        constexpr int kTargetRing = 36;
        Caster caster{ from_x, from_y, cast.level, target, to_x, to_y, cast.merc };
        if (other_player && skill->item_target != 1 && skill->item_target != 2 && skill->item_target != 3) caster.target_player = other_player->id;
        if (effect == kTargetRing) {
            if (target < 0) return false;
            caster.x = to_x; caster.y = to_y;                   // FUN_0056d400's centre: the target
            fire(*skill, now_ms, caster);
            return true;
        }
        if (missile_skill(*skill)) { fire(*skill, now_ms, caster); return true; }
        if (cast.merc) {
            if (cast.level >= 1 && merc_add_state(*skill, cast.level, now_ms)) return true;
            if (!spot_skill(*skill) || (skill->srvdofunc != ServerDoFunction::kCurse && skill->srvdofunc != ServerDoFunction::kConfuse)) return false;
            spot(*skill, now_ms, caster);
            return true;
        }
        // The player's do reads its own target and cast point (Hero::attack_mon, cast_x / cast_y): the cast's for it.
        struct Keep {
            Hero& hero;
            int attack_mon;
            float cast_x, cast_y;
            ~Keep() { hero.attack_mon = attack_mon; hero.cast_x = cast_x; hero.cast_y = cast_y; }
        } keep{ *actor, actor->attack_mon, actor->cast_x, actor->cast_y };
        actor->attack_mon = target;
        actor->cast_x = to_x; actor->cast_y = to_y;
        if (spot_skill(*skill)) spot(*skill, now_ms, caster);
        else if (summon_skill(*skill)) { summon(*skill, cast.level, to_x, to_y, now_ms); item_summoned = true; }   // the missile pass rebinds its pet foes
        else if (!start_state(*skill, cast.level, now_ms)) return false;
        return true;
    }

// FUN_005c0470 for each of the wearer's layers of the stat (rules::event_skills), on the wearer's seed (+0x20): an
// ItemTgtDo row is cast by the other on itself; no row on these stats has one in 1.14d's Skills.txt (only Teleport,
// a skill when struck), so d2d casts none for it.
// Its layers in the order the wearer's hooks run: the newest key first (rules::item_hooks).
auto Fight::file_worn_hooks(bool merc) -> void {
        d2d::rules::file_hooks(gear_hung_props(*game_data, merc ? actor->character.merc_items : actor->character.items), merc ? actor->merc_hook_filing : actor->hook_filing);
    }

// The stat callbacks come as each item moves (FUN_0055dbc0 after each server move), so a move's change is seen
// before the next one can undo it.
auto Fight::gear_worn(std::uint32_t now_ms) -> void {
        file_worn_hooks(false);
        if (actor->merc) file_worn_hooks(true);
        gear_auras_worn(now_ms);
        if (!remote_monsters) gear_states_worn();   // a joined game's come from its host (S->C 0xa8)
    }

auto Fight::worn_hooks(bool merc, std::span<const int> stats) -> std::vector<d2d::rules::ItemHook> {
        const auto props = gear_hung_props(*game_data, merc ? actor->character.merc_items : actor->character.items);
        auto& filed = merc ? actor->merc_hook_filing : actor->hook_filing;
        d2d::rules::file_hooks(props, filed);
        return d2d::rules::item_hooks(props, stats, filed);
    }

// The five stats player_blow rolls in hook order (Fighter::hook_order): Crushing Blow's FUN_005bffc0, Open Wounds'
// FUN_005bfe60, the freeze's FUN_005bfc60, Howl's FUN_005bfa10 and skill on hit's FUN_005c0470; FUN_005c0c30 walks them
// newest key first. The filing is brought up on a copy: this only reads.
auto Fight::hit_hook_order(bool merc) const -> std::vector<d2d::rules::ItemHook> {
        constexpr std::array kStats{ d2d::rules::kStatHowl, d2d::rules::kStatFreeze, d2d::rules::kStatOpenWounds, d2d::rules::kStatCrushingBlow, d2d::rules::kStatSkillOnHit };
        const auto props = gear_hung_props(*game_data, merc ? actor->character.merc_items : actor->character.items);
        auto filed = merc ? actor->merc_hook_filing : actor->hook_filing;
        d2d::rules::file_hooks(props, filed);
        return d2d::rules::item_hooks(props, kStats, filed);
    }

// FUN_005c0470 casts before it returns to the walk (FUN_005c0c30), so the cast's draws on the wearer's seed come before
// the older hooks', and their Crushing Blow and the leech find the life it left (rules::strike_hooks).
auto Fight::cast_in_hooks(d2d::rules::Fighter& fighter, std::size_t struck_monster, bool merc, std::uint32_t now_ms) -> void {
        fighter.skill_hook = [this, struck_monster, merc, now_ms](const d2d::rules::ItemHook& hook, int roll) {
            if (!merc || (actor->merc && actor->merc->alive())) {
                const bool landing = std::exchange(merc_blow, merc);   // a kill of the cast's is its caster's
                item_event_skill(d2d::rules::event_skill(hook), merc, int(struck_monster), true, true, now_ms, roll);
                merc_blow = landing;
            }
            return monsters[struck_monster].life_fine();
        };
    }

auto Fight::worn_event_skills(int stat, bool merc) -> std::vector<d2d::rules::EventSkill> {
        const std::array stats{ stat };
        std::vector<d2d::rules::EventSkill> out;
        for (const auto& hook : worn_hooks(merc, stats)) out.push_back(d2d::rules::event_skill(hook));
        return out;
    }

auto Fight::item_event_skills(int stat, bool merc, int other, bool record, bool record_flag_20, std::uint32_t now_ms) -> void {
        if (merc && (!actor->merc || !actor->merc->alive())) return;
        for (const auto& event_skill : worn_event_skills(stat, merc)) item_event_skill(event_skill, merc, other, record, record_flag_20, now_ms);
    }

// One event skill's chance and cast (FUN_005c0470), by the player or the merc.
auto Fight::item_event_skill(const d2d::rules::EventSkill& event_skill, bool merc, int other, bool record, bool record_flag_20, std::uint32_t now_ms, int rolled) -> void {
        const auto* row = game_data->skills.get(event_skill.skill);
        auto& seed = merc ? actor->merc->seed : actor->seed;
        const auto cast = rolled >= 0 ? d2d::rules::event_cast_rolled(event_skill.chance, rolled, other >= 0, row != nullptr, row && row->item_tgt_do)
                                      : d2d::rules::event_cast(event_skill.chance, record, record_flag_20, other >= 0, row != nullptr, row && row->item_tgt_do, seed);
        if (cast.cast && !cast.by_other)
            static_cast<void>(item_cast({ .skill = event_skill.skill, .level = event_skill.level, .target = other, .merc = merc, .item_flag = cast.item_flag }, now_ms));   // a refused cast is no cast
    }

// FUN_005c0670 (item event 30: killed, 10; levelup, 12) for each of the wearer's layers of stat 197 / 199, on the
// wearer's seed: the roll alone, the skill bounded by the Skills table, cast by the wearer, the helpers' flag 0.
// The merc's own death (event 10 on it, its killer the other) comes here as the hit takes its life, before DT.
auto Fight::death_level_skills(int stat, bool merc, int other, std::uint32_t now_ms, const Hero::Striker& killer) -> void {
        const bool dying = merc && stat == d2d::rules::kStatSkillOnDeath;
        if (merc && (!actor->merc || (!actor->merc->alive() && !dying))) return;
        const bool killer_player = killer.kind == 0 && hero_of(killer.id), killer_object = killer.kind == 2;
        for (const auto& event_skill : worn_event_skills(stat, merc)) {
            auto& seed = merc ? actor->merc->seed : actor->seed;
            const auto cast = d2d::rules::death_level_cast(event_skill.chance, other >= 0 || killer_player || killer_object,
                                                           game_data->skills.get(event_skill.skill) != nullptr, seed);
            if (cast.cast)
                static_cast<void>(item_cast({ .skill = event_skill.skill, .level = event_skill.level, .target = other, .merc = merc,
                                              .target_player = killer_player ? killer.id : -1,
                                              .spot = killer_object ? std::optional{ std::pair{ killer.x, killer.y } } : std::nullopt, .dying = dying }, now_ms));   // a refused cast is no cast
        }
    }

}  // namespace d2d::game
