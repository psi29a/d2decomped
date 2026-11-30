// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Where a new character's start items go (FUN_00534f10 -> FUN_00534d60, in
// CharStats slot order, each count of them): a beltable one into the belt
// (FUN_0063c600: rules::belt_box, the worn belt's boxes), one with a loc onto
// that body slot when its type takes it, it's empty and the hands pair
// (FUN_005606b0 -> FUN_0063de60), the rest and those that can't into the
// best free spot of the class's Inventory.txt grid (FUN_00560200 ->
// FUN_0063b950: rules::free_spot); no spot, not given. No game data: the
// tables typed in.

#include <character_store.hpp>
#include <d2s_items.hpp>
#include <gamedata.hpp>
#include <rules.hpp>
#include <wear.hpp>

#include <cassert>
#include <cstddef>
#include <cstdio>
#include <exception>
#include <string>
#include <vector>

using namespace d2d::game;
namespace location = d2d::d2s::item_location;

namespace {

std::vector<const d2d::d2s::Item*> all(const NewCharacter& made, const std::string& code) {
    std::vector<const d2d::d2s::Item*> found;
    for (const auto& item : made.items)
        if (item.code == code) found.push_back(&item);
    return found;
}

// Every inventory item inside the cols x rows grid, no two on one cell.
bool tidy(const GameData& game_data, const NewCharacter& made, int cols, int rows) {
    std::vector<int> cells(std::size_t(cols * rows));
    for (const auto& item : made.items) {
        if (item.location != location::kStored) continue;
        const auto [width, height] = d2d::rules::item_size(game_data.rules, item.code);
        if (item.column < 0 || item.row < 0 || item.column + width > cols || item.row + height > rows) return false;
        for (int row = item.row; row < item.row + height; ++row)
            for (int column = item.column; column < item.column + width; ++column)
                if (cells[std::size_t(row * cols + column)]++) return false;
    }
    return true;
}

}  // namespace

int main() try {
    GameData game_data;
    auto& tables = game_data.rules;
    tables.types["weap"] = {};
    tables.types["jave"] = { .equiv = { "weap", "" }, .body = { 4, 5 } };
    tables.types["swor"] = { .equiv = { "weap", "" }, .body = { 4, 5 } };
    tables.types["shie"] = { .body = { 4, 5 } };
    tables.types["tors"] = { .body = { 3, 0 } };
    tables.types["bowq"] = { .body = { 4, 5 } };
    tables.types["bowq"].quiver = "bow";                                  // ItemTypes Quiver: only a bow's hand pairs
    tables.types["hpot"] = { .beltable = true };
    for (const char* type : { "scro", "box" }) tables.types[type] = {};
    tables.item_info["jav"] = { .width = 1, .height = 3, .type = "jave", .kind = 2 };
    tables.item_info["ssd"] = { .width = 1, .height = 3, .type = "swor", .kind = 2 };
    tables.item_info["buc"] = { .width = 2, .height = 2, .type = "shie", .kind = 1 };
    tables.item_info["qui"] = { .width = 2, .height = 3, .type = "tors", .kind = 1 };
    tables.item_info["aqv"] = { .width = 1, .height = 3, .type = "bowq" };
    tables.item_info["hp1"] = { .type = "hpot" };
    tables.item_info["tsc"] = { .type = "scro" };
    tables.item_info["isc"] = { .type = "scro" };
    tables.item_info["box"] = { .width = 2, .height = 2, .type = "box" };
    tables.item_base["hp1"] = { .autobelt = true };

    // 1.14d's Amazon: the hands, four potions across the default belt's four
    // boxes, the scrolls from the bottom right of the 10 x 4 grid up.
    game_data.inv_layout[0].cols = 10; game_data.inv_layout[0].rows = 4;
    game_data.class_start[0].items = { { "jav", "rarm", 1 }, { "buc", "larm", 1 }, { "hp1", "", 4 }, { "tsc", "", 1 }, { "isc", "", 1 } };
    d2d::rules::Rng rng(1);
    auto made = new_character(game_data, 0, "Places", false, true, rng);
    assert(made.items.size() == 8);
    assert(all(made, "jav")[0]->location == location::kEquipped && all(made, "jav")[0]->slot == 4);
    assert(all(made, "buc")[0]->location == location::kEquipped && all(made, "buc")[0]->slot == 5);
    for (int box = 0; box < 4; ++box) assert(all(made, "hp1")[std::size_t(box)]->location == location::kBelt && all(made, "hp1")[std::size_t(box)]->column == box);
    assert(all(made, "tsc")[0]->location == location::kStored && all(made, "tsc")[0]->column == 9 && all(made, "tsc")[0]->row == 3);
    assert(all(made, "isc")[0]->column == 9 && all(made, "isc")[0]->row == 2);

    // A longer list on a 10 x 6 grid: the potions past the belt's four boxes,
    // a quiver the sword won't pair with and ten scrolls all in the grid, none
    // on another; the armour on the torso.
    game_data.inv_layout[3].cols = 10; game_data.inv_layout[3].rows = 6;
    game_data.class_start[3].items = { { "box", "", 1 }, { "hp1", "", 8 }, { "tsc", "", 10 }, { "qui", "tors", 1 }, { "ssd", "rarm", 1 }, { "aqv", "larm", 1 } };
    made = new_character(game_data, 3, "Places", false, true, rng);
    assert(made.items.size() == 22);
    assert(tidy(game_data, made, 10, 6));
    int in_belt = 0;
    for (const auto* potion : all(made, "hp1")) in_belt += potion->location == location::kBelt;
    assert(in_belt == 4);
    assert(all(made, "qui")[0]->location == location::kEquipped && all(made, "qui")[0]->slot == 3);
    assert(all(made, "ssd")[0]->location == location::kEquipped && all(made, "ssd")[0]->slot == 4);
    assert(all(made, "aqv")[0]->location == location::kStored && all(made, "aqv")[0]->quantity == 250);   // its loc's 250 all the same
    for (const auto* scroll : all(made, "tsc")) assert(scroll->location == location::kStored);

    // A full grid: what doesn't fit isn't given. A count of 0: none.
    game_data.inv_layout[1].cols = 2; game_data.inv_layout[1].rows = 1;
    game_data.class_start[1].items = { { "tsc", "", 3 }, { "isc", "", 0 } };
    made = new_character(game_data, 1, "Places", false, true, rng);
    assert(made.items.size() == 2 && tidy(game_data, made, 2, 1));
    std::puts("OK: start items go to the belt, their body slot or the class's inventory grid (FUN_00534d60)");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_new_character_places: %s\n", error.what());
    return 1;
}
