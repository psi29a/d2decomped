// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The order a worn set of items' event hooks were filed in (game::gear_hung_props -> rules::item_hooks), as game.exe
// hangs them: FUN_0055c2c0 puts an item on (FUN_00663cc0 rebuilds its set's list first, then FUN_00627910 hangs the
// item's list), a loaded item's gems follow it (FUN_00531210 case 6 -> FUN_00562660), and a set's list is filled row
// by row for the piece that last went on. docs/research/re/skills.md "Item stats". No game data needed.
#include <character.hpp>
#include <d2s_items.hpp>
#include <gamedata.hpp>
#include <item_events.hpp>

#include <array>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <utility>
#include <vector>

namespace {

using d2d::d2s::Item;
using d2d::rules::ItemHook;

constexpr int kFreeze = d2d::rules::kStatFreeze, kHowl = d2d::rules::kStatHowl, kStupid = d2d::rules::kStatStupidity, kHit = d2d::rules::kStatSkillOnHit;
constexpr int kHeal = d2d::rules::kStatHealAfterKill;

// A worn item in body slot `slot`, put on at `stamp` (0: a save's, not yet put on again).
Item worn(int id, int slot, std::uint32_t stamp) {
    Item item{ .code = "cap" };
    item.id = id;
    item.location = d2d::d2s::item_location::kEquipped;
    item.slot = slot;
    item.set_stamp = stamp;
    return item;
}

// The keys of `stats` in the order the wearer's event walk runs them, the stat of each.
std::vector<int> walk(const d2d::game::GameData& game_data, const std::vector<Item>& items) {
    const std::array stats{ kHeal, kHowl, kStupid, kFreeze, kHit };
    std::vector<int> out;
    for (const auto& hook : d2d::rules::item_hooks(d2d::game::gear_hung_props(game_data, items), stats)) out.push_back(hook.stat);
    return out;
}

}   // namespace

int main() try {
    d2d::game::GameData game_data;
    {   // A loaded item's gems go on after it (FUN_00562660: the gem's list hung on the holder's, already worn), so
        // the jewel's howl is filed after the weapon's freeze, though its key is the smaller; the next item after both.
        auto weapon = worn(1, d2d::d2s::body_location::kFirst, 0);
        weapon.props = { { kFreeze, 0, 2 } };
        auto& jewel = weapon.socketed_items.emplace_back();
        jewel.props = { { kHowl, 0, 8 } };
        auto helm = worn(2, d2d::d2s::body_location::kFirst + 1, 0);
        helm.props = { { kStupid, 0, 3 } };
        std::vector<Item> items;
        items.push_back(std::move(weapon));
        items.push_back(std::move(helm));
        assert((walk(game_data, items) == std::vector<int>{ kStupid, kHowl, kFreeze }));
        // Put on again (stamped), the gem's list is already in the holder's: one list, its keys filed smallest first.
        items.front().set_stamp = 1;
        assert((walk(game_data, items) == std::vector<int>{ kFreeze, kHowl, kStupid }));
    }
    {   // A full set's list: filled row by row before the piece that last went on is hung, whatever went on after it.
        game_data.rules.sets.resize(2);
        for (int row = 0; row < 2; ++row) game_data.rules.sets[std::size_t(row)].set = 0;
        game_data.rules.properties["hit"] = { { .func = 1, .stat = kHit } };
        game_data.rules.properties["howl"] = { { .func = 1, .stat = kHowl } };
        auto& bonus = game_data.rules.set_bonuses.emplace_back();
        bonus.pieces = 2;
        bonus.full = { { "hit", "", 5, 5 }, { "howl", "", 9, 9 } };
        auto first = worn(1, d2d::d2s::body_location::kFirst, 1);
        first.quality = 5;
        first.set_id = 0;
        first.props = { { kFreeze, 0, 2 } };
        auto last = worn(2, d2d::d2s::body_location::kFirst + 1, 2);
        last.quality = 5;
        last.set_id = 1;
        last.props = { { kStupid, 0, 3 } };
        auto ring = worn(3, d2d::d2s::body_location::kFirst + 2, 3);
        ring.props = { { kHeal, 0, 4 } };
        std::vector<Item> items;
        items.push_back(std::move(first));
        items.push_back(std::move(last));
        items.push_back(std::move(ring));
        // Filed: the first piece's freeze, the set's hit then howl (its rows), the last piece's stupidity, the ring's heal.
        assert((walk(game_data, items) == std::vector<int>{ kHeal, kStupid, kHowl, kHit, kFreeze }));
    }
    std::printf("OK: gear hook filing order\n");
    return 0;
} catch (const std::exception& error) {
    std::printf("FAIL: %s\n", error.what());
    return 1;
}
