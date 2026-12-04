// SPDX-License-Identifier: GPL-3.0-or-later
// unit_filing.hpp: the players' and monsters' order in the client's room lists.
#include "unit_filing.hpp"

#include "render/overhead.hpp"

#include <algorithm>
#include <cstdint>
#include <span>
#include <utility>
#include <vector>

namespace d2d::client {

void UnitFiling::step(std::span<const Unit> units, std::span<const int> in_play) {
    const auto holds = [](std::span<const int> rooms_in, int room) { return std::ranges::find(rooms_in, room) != rooms_in.end(); };
    const auto key = [](const Unit& unit) { return std::pair{ unit.type, unit.id }; };
    // Gone, or its room out of play (FUN_0053a9b0 takes it off the client).
    std::erase_if(filed, [&](const auto& entry) {
        const auto unit = std::ranges::find_if(units, [&](const Unit& seen) { return key(seen) == entry.first; });
        return unit == units.end() || !holds(in_play, unit->room);
    });
    // The packets first: units new to the client. A room just come into play sends its units newest
    // first; one made in a room already in play comes as the server made it.
    std::vector<const Unit*> brought, made;
    for (const auto& unit : units)
        if (holds(in_play, unit.room) && !filed.contains(key(unit))) (holds(rooms, unit.room) ? made : brought).push_back(&unit);
    std::ranges::stable_sort(brought, [](const Unit* first, const Unit* second) { return first->server_stamp > second->server_stamp; });
    std::ranges::stable_sort(made, [](const Unit* first, const Unit* second) { return first->server_stamp < second->server_stamp; });
    for (const auto* list : { &brought, &made })
        for (const Unit* unit : *list) filed[key(*unit)] = { unit->room, next++ };
    // Then the sync, players' table then monsters', each in its walk: a unit now in another room heads it.
    std::vector<const Unit*> moved;
    for (const auto& unit : units)
        if (const auto found = filed.find(key(unit)); found != filed.end() && found->second.room != unit.room) moved.push_back(&unit);
    std::ranges::sort(moved, [](const Unit* first, const Unit* second) {
        return first->type != second->type ? first->type < second->type : overhead_walk_before(first->id, second->id);
    });
    for (const Unit* unit : moved) filed[key(*unit)] = { unit->room, next++ };
    rooms.assign(in_play.begin(), in_play.end());
}

std::uint32_t UnitFiling::of(int type, std::uint32_t id) const {
    const auto found = filed.find({ type, id });
    return found == filed.end() ? 0 : found->second.stamp;
}

}  // namespace d2d::client
