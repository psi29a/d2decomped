// SPDX-License-Identifier: GPL-3.0-or-later
// The States.txt rows the gear's stat 98 puts on its wearer: a full set's
// fullsetgeneric (its glow) or Trang-Oul's monsterset (its disguise).
// docs/research/re/gear-states.md has the trace.
#include "fight.hpp"

#include "character.hpp"
#include "gamedata.hpp"

#include <d2s_items.hpp>
#include <item_events.hpp>

#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <string_view>
#include <utility>
#include <vector>

namespace d2d::game {

// FUN_0055b800 (ItemMode.cpp), the unit's stat callback, case 0x62 (LAB_0055bd7e): the key's layer is a States.txt row
// under the table's count (+0xc4). It is called as a list with the stat goes on the unit or comes off it, with the
// stat's new sum. A set's list (FUN_00663b40) is made anew by every requirements pass (FUN_0055dbc0's last loop: each
// worn piece's stats off, FUN_0055c730, which frees it, then on, FUN_0055c2c0), so after an item move the state has
// gone off and on again: a disguise an act change took off is back. The piece's stamp (rules::stats_on, new on every
// pass) tells one such list from the next.
// ponytail: a level's relink (FUN_0055f500) moves the items' own lists too, not a set's; no 1.14d item has the stat.
auto Fight::gear_states_worn() -> void {
        std::vector<Hero::GearStateSource> sources;
        const auto add = [&](const std::vector<d2d::d2s::Item>& items, bool merc) {
            for (const auto& [prop, hung, item] : gear_hung_props(*game_data, items)) {
                if (prop.stat != d2d::rules::kStatState || prop.value == 0) continue;
                const int row = prop.param & 0xffff;
                if (std::size_t(row) < game_data->state_names.size()) sources.push_back({ .row = row, .item = item, .merc = merc, .stamp = std::uint32_t(hung >> 32), .value = prop.value });
            }
        };
        add(actor->character.items, false);
        if (actor->merc && actor->merc->alive()) add(actor->character.merc_items, true);
        if (sources == actor->gear_state_sources) return;
        const auto before = std::exchange(actor->gear_state_sources, std::move(sources));
        auto running = before;                                  // the lists on the unit as each callback comes
        // Two lists can be alike (an item with the stat twice): each counts, so one of them can come or go alone.
        auto added = actor->gear_state_sources;
        std::vector<Hero::GearStateSource> gone;
        for (const auto& old : before) {
            if (const auto same = std::ranges::find(added, old); same != added.end()) added.erase(same);
            else gone.push_back(old);
        }
        const auto call = [&](const Hero::GearStateSource& changed) {
            int total = 0;
            for (const auto& source : running) if (source.row == changed.row && source.merc == changed.merc) total += source.value;
            gear_state_changed(changed.row, changed.merc, total);
        };
        for (const auto& old : gone) { running.erase(std::ranges::find(running, old)); call(old); }
        for (const auto& fresh : added) { running.push_back(fresh); call(fresh); }
    }

// The callback's case: a nonzero sum on a unit without the state (FUN_00639df0) ends the others of its States.txt group
// (FUN_0056c740(unit, state, 0)) and sets it (FUN_00639db0); a 0 on one with it ends its whole group
// (FUN_0056c740(unit, state, 1)) and clears it. Otherwise nothing. FUN_00639e30 marks it for the clients.
auto Fight::gear_state_changed(int row, bool merc, int total) -> void {
        const Hero::GearState state{ .row = row, .merc = merc };
        if (std::ranges::contains(actor->gear_states, state) == (total != 0)) return;
        const auto& name = game_data->state_names[std::size_t(row)];
        if (const int group = state_group(name); group != 0) {
            end_gear_states(*actor, merc, group);
            std::erase_if(merc ? actor->merc_self_states : actor->self_states, [&](const SelfState& held) {
                const auto* skill = game_data->skills.get(held.skill);
                return skill && state_group(skill->aurastate) == group;
            });
            // The merc's own Frozen Armor is one of its states too.
            const auto* own = merc && actor->merc_buff.skill >= 0 ? game_data->skills.get(actor->merc_buff.skill) : nullptr;
            if (own && state_group(own->aurastate) == group) actor->merc_buff = {};
        }
        if (total != 0) actor->gear_states.push_back(state);
        else std::erase(actor->gear_states, state);
    }

// FUN_0056c740's walk over the gear's states: those of the States.txt group end. False: none was on, or the group is 0.
auto Fight::end_gear_states(Hero& hero, bool merc, int group) const -> bool {
        return group != 0 && std::erase_if(hero.gear_states, [&](const Hero::GearState& state) {
            return state.merc == merc && state_group(game_data->state_names[std::size_t(state.row)]) == group;
        }) > 0;
    }

auto Fight::gear_states(const Hero& hero, bool merc) const -> std::vector<std::string_view> {
        std::vector<std::string_view> out;
        for (const auto& state : hero.gear_states)
            if (state.merc == merc && std::size_t(state.row) < game_data->state_names.size()) out.emplace_back(game_data->state_names[std::size_t(state.row)]);
        return out;
    }

}  // namespace d2d::game
