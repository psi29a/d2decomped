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
#include <iterator>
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
auto Fight::gear_aura_pulse(std::size_t index, std::uint32_t now_ms) -> void {
        auto& event = actor->gear_aura_events[index];
        const auto* skill = game_data->skills.get(event.skill);
        const bool alive = event.merc ? actor->merc && actor->merc->alive() : !dead();
        const auto aura = std::ranges::find_if(actor->gear_auras, [&](const Hero::GearAura& worn) { return worn.skill == event.skill && worn.merc == event.merc; });
        if (!skill || !alive) {
            event.next = Hero::GearAura::kDropped;
            if (aura != actor->gear_auras.end() && std::ranges::all_of(actor->gear_aura_events, [&](const Hero::GearAuraEvent& armed) {
                    return armed.skill != event.skill || armed.merc != event.merc || armed.next == Hero::GearAura::kDropped; }))
                aura->next = Hero::GearAura::kDropped;
            return;
        }
        if (aura == actor->gear_auras.end()) { event.next = Hero::GearAura::kDropped; return; }   // the stat at 0: dropped, gone next look
        event.next = aura_due(*skill, aura->level, now_ms);
        aura->cast = true;
        aura->next = Hero::GearAura::kDropped;
        for (const auto& armed : actor->gear_aura_events)
            if (armed.skill == aura->skill && armed.merc == aura->merc) aura->next = std::min(aura->next, armed.next);
        gear_aura_cast(*skill, aura->level, event.merc, now_ms);
    }

// A frame of the gear's: its event hooks filed as it changes, then its auras' pulses due (unit event 9, FUN_0056fe40),
// each on its own clock, in a town too: the unit's events run in any room, the callback that arms them is on it before
// its items load (FUN_005348c0, a merc's FUN_00573cb0), and FUN_0056f7f0 refuses in a town (0x56f87e) only while the
// unit has a skill selected (FUN_00620250) whose row isn't InTown. A do's own rules hold there: a friendly aura is on
// its holder (FUN_0056b740) and on no ally (aurafilter 0x2000), an enemy one strikes no one.
auto Fight::gear_aura_frame(std::uint32_t now_ms) -> void {
        gear_worn(now_ms);
        for (std::size_t k = 0; k < actor->gear_aura_events.size(); ++k)
            if (now_ms >= actor->gear_aura_events[k].next) gear_aura_pulse(k, now_ms);
    }

// FUN_0056f7f0 for a gear aura: the player's do function as its own aura's, the merc's at its spot and level.
auto Fight::gear_aura_cast(const d2d::rules::Skill& skill, int lvl, bool merc, std::uint32_t now_ms) -> void {
        if (!merc) { player_aura_pulse(skill, lvl, now_ms); return; }
        if (!actor->merc) return;
        const auto merc_env = merc_calc_env();
        if (skill.srvdofunc == ServerDoFunction::kFriendlyAura) prayer_pulse(skill, lvl, merc_env, actor->merc->unit.x, actor->merc->unit.y);
        else if (skill.srvdofunc == ServerDoFunction::kRedemption) redemption_pulse(skill, lvl, true, now_ms);
        else enemy_pulse(skill, lvl, merc_env, actor->merc->unit.x, actor->merc->unit.y, {}, merc_foe_id(), now_ms);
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
// The stat callback's owner is the item whose list pushed the change (FUN_00626e10 / FUN_006269f0 pass the list's
// +0x44), so each item has its own event: a second item with the same aura pulses a second time, both at the summed
// level, and one taken off while another keeps the sum above 0 leaves its event running. A sum of 0 turns the aura off
// (FUN_005bf5d0). The callbacks come in the gear's order.
// 0x5c0be0: an event of the unit's by its three keys.
auto Fight::gear_auras_worn(std::uint32_t now_ms) -> void {
        std::vector<Hero::GearAuraSource> sources;
        const auto add = [&](const std::vector<d2d::d2s::Item>& items, bool merc) {
            for (const auto& [prop, hung, item] : gear_hung_props(*game_data, items)) {
                if (prop.stat != d2d::rules::kStatItemAura) continue;
                const int skill = prop.param & 0xffff;
                const auto* row = game_data->skills.get(skill);
                if (!row || !row->aura || row->aurastate.empty() || !game_data->states.contains(row->aurastate)) continue;
                const auto had = std::ranges::find_if(sources, [&](const Hero::GearAuraSource& source) { return source.skill == skill && source.merc == merc && source.item == item; });
                if (had != sources.end()) had->value += prop.value;
                else sources.push_back({ .skill = skill, .item = item, .merc = merc, .value = prop.value });
            }
        };
        add(actor->character.items, false);
        if (actor->merc) add(actor->character.merc_items, true);
        const auto total = [&](int skill, bool merc) {
            int sum = 0;
            for (const auto& source : actor->gear_aura_sources) if (source.skill == skill && source.merc == merc) sum += source.value;
            return sum;
        };
        const auto changed = [&](const Hero::GearAuraSource& source) {
            const auto had = std::ranges::find_if(actor->gear_aura_sources, [&](const Hero::GearAuraSource& old) { return old.skill == source.skill && old.merc == source.merc && old.item == source.item; });
            return had == actor->gear_aura_sources.end() || had->value != source.value;
        };
        std::vector<Hero::GearAuraSource> calls;                // in the gear's order, then the ones taken off
        for (const auto& source : sources) if (changed(source)) calls.push_back(source);
        for (const auto& old : actor->gear_aura_sources)
            if (std::ranges::none_of(sources, [&](const Hero::GearAuraSource& source) { return source.skill == old.skill && source.merc == old.merc && source.item == old.item; }))
                calls.push_back({ .skill = old.skill, .item = old.item, .merc = old.merc, .value = 0 });
        actor->gear_aura_sources = std::move(sources);
        for (const auto& call : calls) gear_aura_changed(call.skill, call.merc, call.item, total(call.skill, call.merc), now_ms);
        // A holder alive again: its events dropped while it was dead run again.
        for (auto& event : actor->gear_aura_events) {
            const bool alive = event.merc ? actor->merc && actor->merc->alive() : !dead();
            const auto* row = game_data->skills.get(event.skill);
            if (event.next == Hero::GearAura::kDropped && alive && row && total(event.skill, event.merc) > 0) event.next = aura_due(*row, total(event.skill, event.merc), now_ms);
        }
        for (auto& aura : actor->gear_auras) {
            aura.next = Hero::GearAura::kDropped;
            for (const auto& event : actor->gear_aura_events)
                if (event.skill == aura.skill && event.merc == aura.merc) aura.next = std::min(aura.next, event.next);
        }
    }

// FUN_005bf510 (a sum above 0): the item's event dropped and armed again at that level, an `immediate` row cast at
// once; FUN_005bf5d0 (0): the aurastate off, its list freed, the event dropped. Neither looks at the holder's life.
auto Fight::gear_aura_changed(int skill, bool merc, int item, int total, std::uint32_t now_ms) -> void {
        const auto* row = game_data->skills.get(skill);
        if (!row) return;
        auto aura = std::ranges::find_if(actor->gear_auras, [&](const Hero::GearAura& worn) { return worn.skill == skill && worn.merc == merc; });
        if (total <= 0) {
            std::erase_if(actor->gear_aura_events, [&](const Hero::GearAuraEvent& event) { return event.skill == skill && event.merc == merc; });
            if (aura != actor->gear_auras.end()) actor->gear_auras.erase(aura);
            return;
        }
        if (aura == actor->gear_auras.end()) {
            actor->gear_auras.push_back({ .skill = skill, .level = total, .merc = merc, .next = Hero::GearAura::kDropped });
            aura = std::prev(actor->gear_auras.end());
        }
        aura->level = total;
        const auto event = std::ranges::find_if(actor->gear_aura_events, [&](const Hero::GearAuraEvent& had) { return had.skill == skill && had.merc == merc && had.item == item; });
        const std::uint32_t next = aura_due(*row, total, now_ms);
        if (event != actor->gear_aura_events.end()) event->next = next;
        else actor->gear_aura_events.push_back({ .skill = skill, .item = item, .merc = merc, .next = next });
        aura->next = std::min(aura->next, next);
        if (!row->immediate) return;
        aura->cast = true;
        gear_aura_cast(*row, total, merc, now_ms);
    }

// FUN_0055f500 after a level: each contributing item's list taken off (FUN_006277f0) and hung again (FUN_00627910)
// in the inventory's order, so each aura item's change comes twice, the sum without it, then with it. The player's
// only: the merc's level-up (FUN_00572840) sets its stats and relinks nothing (game-calls.tsv lists its callees).
auto Fight::gear_auras_relinked(std::uint32_t now_ms) -> void {
        const std::vector<Hero::GearAuraSource> sources = actor->gear_aura_sources;   // kept: a cast's kill can level the player, and gear_worn files the list again
        for (const auto& source : sources) {
            if (source.merc) continue;
            int sum = 0;
            for (const auto& other : sources) if (other.skill == source.skill && !other.merc) sum += other.value;
            gear_aura_changed(source.skill, false, source.item, sum - source.value, now_ms);
            gear_aura_changed(source.skill, false, source.item, sum, now_ms);
        }
    }

auto Fight::gear_aura_states(const Hero& hero, bool merc) const -> std::vector<std::string_view> {
        std::vector<std::string_view> out;
        for (const auto& worn : hero.gear_auras) {
            const auto* skill = worn.merc == merc && worn.on() ? game_data->skills.get(worn.skill) : nullptr;
            if (skill && !std::ranges::contains(out, std::string_view(skill->aurastate)))
                out.emplace_back(skill->aurastate);
        }
        for (const auto name : gear_states(hero, merc)) out.push_back(name);   // a full set's
        return out;
    }

}  // namespace d2d::game
