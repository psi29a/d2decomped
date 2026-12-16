// SPDX-License-Identifier: GPL-3.0-or-later
// The gear's auras (item_aura, stat 151): kept in step with what the player
// and the merc wear, pulsing on their own clocks (unit event 9), their look.
// docs/research/re/skills.md "The gear's auras" has the trace.
#include "fight.hpp"

#include "ai/units.hpp"
#include "character.hpp"
#include "gamedata.hpp"

#include <d2s_items.hpp>
#include <item_events.hpp>
#include <skills.hpp>

#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <string_view>
#include <utility>
#include <vector>

namespace d2d::game {

// FUN_0056fe40, unit event 9 (slot 9 of the player table 0x6e1810 and the
// monster table 0x6e2490, so the merc's too): with the skill's aurastate in
// the States table and its holder not dead (FUN_005541b0: a player in mode
// 0 / 0x11, a monster in 0 / 0xc), the level is the holder's stat 151 at
// that skill, every item's summed; above 0 the aura casts
// (FUN_0056f7f0(skill, level, 1, 1, 0): its do function, as the player's
// own pulse) and the next pulse is armed (FUN_0056ce70: aura_due at that
// level). Otherwise the event is dropped (FUN_00540e60(9, item)): the aura
// stays off until its holder lives and wears it again (gear_auras_worn).
// ponytail: a merc's Redemption (Phoenix) pulses nothing: d2d's merc has no corpse walk.
auto Fight::gear_aura_pulse(std::size_t index, std::uint32_t now_ms) -> void {
        auto& worn = actor->gear_auras[index];
        const auto* skill = game_data->skills.get(worn.skill);
        const bool alive = worn.merc ? actor->merc && actor->merc->alive() : !dead();
        if (!skill || !alive) { worn.next = Hero::GearAura::kDropped; return; }
        worn.next = aura_due(*skill, worn.level, now_ms);
        worn.cast = true;
        gear_aura_cast(*skill, worn.level, worn.merc, now_ms);
    }

// FUN_0056f7f0 for a gear aura: the player's do function as its own aura's, the merc's at its spot and level.
auto Fight::gear_aura_cast(const d2d::rules::Skill& skill, int lvl, bool merc, std::uint32_t now_ms) -> void {
        if (!merc) { player_aura_pulse(skill, lvl, now_ms); return; }
        if (!actor->merc) return;
        const auto merc_env = merc_calc_env();
        if (skill.srvdofunc == ServerDoFunction::kFriendlyAura) prayer_pulse(skill, lvl, merc_env, actor->merc->unit.x, actor->merc->unit.y);
        else if (skill.srvdofunc != ServerDoFunction::kRedemption)
            enemy_pulse(skill, lvl, merc_env, actor->merc->unit.x, actor->merc->unit.y, {}, merc_foe_id(), now_ms);
    }

// FUN_0055b800 (ItemMode.cpp), the unit's stat callback, case 0x97: a
// new value of stat 151 at a skill's layer calls FUN_005bf510(unit, item,
// skill, value), which for a row with the aura flag (+4 & 0x20) and an
// aurastate (+0x80) in the States table drops that item's event 9, arms a
// new one at FUN_0056cd50's frame (aura_due at the new level) and, for a
// row with `immediate` (+5 & 0x80), casts at once (FUN_0056f7f0(skill,
// value, 1, 1, 0)). A value of 0 calls FUN_005bf5d0: the aurastate off,
// its list freed, the event dropped. d2d keeps one entry a skill and holder
// (the player's gear, the merc's) and arms it again when its level changes.
// ponytail: game.exe keys event 9 by the item, so a second item with the same aura arms a second pulse
// (both at the summed level); d2d pulses once.
auto Fight::gear_auras_worn(std::uint32_t now_ms) -> void {
        std::vector<Hero::GearAura> worn;
        const auto add = [&](const std::vector<d2d::d2s::Item>& items, bool merc) {
            for (const auto& aura : d2d::rules::item_auras(gear_props(*game_data, items))) {
                const auto* row = game_data->skills.get(aura.skill);
                if (!row || !row->aura || row->aurastate.empty() || !game_data->states.contains(row->aurastate)) continue;
                worn.push_back({ .skill = aura.skill, .level = aura.level, .merc = merc });
            }
        };
        add(actor->character.items, false);
        if (actor->merc) add(actor->character.merc_items, true);
        std::vector<std::size_t> cast_now;
        for (std::size_t k = 0; k < worn.size(); ++k) {
            auto& aura = worn[k];
            const bool alive = aura.merc ? actor->merc->alive() : !dead();
            const auto had = std::ranges::find_if(actor->gear_auras, [&](const Hero::GearAura& old) { return old.skill == aura.skill && old.merc == aura.merc; });
            // The same level and still pulsing (or dropped while its holder is dead): its clock goes on.
            if (had != actor->gear_auras.end() && had->level == aura.level && (had->next != Hero::GearAura::kDropped || !alive)) {
                aura.next = had->next;
                aura.cast = had->cast;
                continue;
            }
            if (!alive) { aura.next = Hero::GearAura::kDropped; continue; }
            const auto* row = game_data->skills.get(aura.skill);
            aura.next = aura_due(*row, aura.level, now_ms);
            // A new level re-arms it (FUN_005bf510) but leaves what its pulses put; a new one casts at once only if
            // `immediate`, else its effects wait for its first pulse.
            aura.cast = row->immediate || (had != actor->gear_auras.end() && had->on());
            if (row->immediate) cast_now.push_back(k);
        }
        actor->gear_auras = std::move(worn);
        for (const std::size_t index : cast_now) {
            const auto& aura = actor->gear_auras[index];
            if (const auto* row = game_data->skills.get(aura.skill)) gear_aura_cast(*row, aura.level, aura.merc, now_ms);
        }
    }

auto Fight::gear_aura_states(const Hero& hero, bool merc) const -> std::vector<std::string_view> {
        std::vector<std::string_view> out;
        for (const auto& worn : hero.gear_auras) {
            const auto* skill = worn.merc == merc && worn.on() ? game_data->skills.get(worn.skill) : nullptr;
            if (skill && (skill->srvdofunc == ServerDoFunction::kEnemyAura || skill->srvdofunc == ServerDoFunction::kHolyFreeze)
                && !std::ranges::contains(out, std::string_view(skill->aurastate)))
                out.emplace_back(skill->aurastate);
        }
        return out;
    }

}  // namespace d2d::game
