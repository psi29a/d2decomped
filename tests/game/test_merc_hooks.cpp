// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The order a mercenary's item event hooks are filed in: its load ends with the requirements pass, the merc having
// unit flag 0x200 (FUN_00573270, FUN_0056ac10 -> FUN_0055df00 -> FUN_0055dbc0). docs/research/re/hireling.md
// "Its items' event hooks". No game data needed.
#include <character.hpp>
#include <d2s_items.hpp>
#include <gamedata.hpp>
#include <item_events.hpp>
#include <level.hpp>
#include <world.hpp>

#include <algorithm>
#include <array>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <initializer_list>
#include <utility>
#include <vector>

namespace {

using namespace d2d::game;
using d2d::d2s::Item;
namespace body = d2d::d2s::body_location;

constexpr int kFreeze = d2d::rules::kStatFreeze, kHowl = d2d::rules::kStatHowl, kStupid = d2d::rules::kStatStupidity;

// A merc's item in body slot `slot` with event stat `stat`, last put on at `stamp` (0: a save's).
Item worn(int id, int slot, std::uint32_t stamp, int stat) {
    Item item{ .code = slot == body::kHead ? "cap" : "qui" };
    item.id = id;
    item.identified = true;
    item.location = d2d::d2s::item_location::kEquipped;
    item.slot = slot;
    item.set_stamp = stamp;
    item.props = { { stat, 0, 2 } };
    return item;
}

// The stats of the merc's hooks in the order its event walk runs them.
std::vector<int> walk(World& world) {
    const std::array stats{ kHowl, kStupid, kFreeze };
    std::vector<int> out;
    for (const auto& hook : world.fight.worn_hooks(true, stats)) out.push_back(hook.stat);
    return out;
}

// A field for the worlds to stand in.
Level make_field() {
    Level field;
    field.id = 2;
    field.ds1 = d2d::ds1::Map(20, 20, 0, 1);
    field.walk.resize(100 * 100);
    return field;
}

}   // namespace

int main() try {
    GameData game_data;
    game_data.rules.sets.resize(1);
    Level field = make_field();
    {   // A loaded set piece is put on again by the pass, so its hooks end up filed after the item read after it.
        World world(&game_data, -1, -1);
        world.level = &field;
        world.fight.enter(&field);
        Character entering;
        entering.expansion = true;
        auto helm = worn(1, body::kHead, 0, kFreeze);
        helm.quality = 5;
        helm.set_id = 0;
        entering.merc_items.push_back(std::move(helm));
        entering.merc_items.push_back(worn(2, body::kTorso, 0, kHowl));
        world.take_character(entering);
        assert((walk(world) == std::vector<int>{ kFreeze, kHowl }));
    }
    std::puts("OK: merc hook filing order");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_merc_hooks: %s\n", error.what());
    return 1;
}
