// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Multi-pass corpse item pickup (FUN_00562f30 / FUN_0055f240): Phase 1 repeats
// body slots 1..12 while one moved, deferring unwearable gear so a later slot's
// +Str/+Dex unlocks earlier slots; Phase 2 runs auto-equip (FUN_00562e00) and
// belt (FUN_0062bad0 / FUN_0063c790) before moving leftovers to inventory.
// Cases are frozen from Game.exe by tools/emu/corpse_pickup_passes.py --inc.

#include <character.hpp>
#include <d2s.hpp>
#include <d2s_items.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <rules.hpp>
#include <world.hpp>

#include <algorithm>
#include <cassert>
#include <cstdio>
#include <exception>
#include <format>
#include <memory>
#include <string>
#include <utility>
#include <vector>

namespace {

enum Kind : int {
    kArmor = 0,
    kRing = 1,
    kWeapon = 2,
    kShield = 3,
    kBow = 4,
    kPotion = 5,
};

enum Dest : int {
    kEquipped = 0,
    kBelt = 1,
    kInventory = 2,
    kCorpse = 3,
};

struct ItemSpec {
    int id = 0;
    int corpse_slot = 0;
    int kind = 0;
    int default_slot = 0;
    int req_str = 0;
    int req_dex = 0;
    int add_str = 0;
    int add_dex = 0;
};

struct Placement {
    int id = 0;
    int dest = 0;
    int slot_or_order = 0;
};

struct Case {
    const char* name = "";
    int base_str = 0;
    int base_dex = 0;
    int inv_cap = 0;
    int belt_cap = 0;
    int ret = 0;
    std::vector<ItemSpec> player_worn;
    std::vector<ItemSpec> corpse_items;
    std::vector<Placement> expected;
};

auto type_for(int kind, int default_slot) -> std::string {
    switch (kind) {
    case kRing: return "ring";
    case kWeapon: return "swor";
    case kShield: return "shld";
    case kBow: return "bow";
    case kPotion: return "hpot";
    case kArmor:
    default: return std::format("ar{:02d}", default_slot);
    }
}

auto build_data() -> d2d::game::GameData {
    d2d::game::GameData data;
    // Fixed 10x1 inventory layout so free_spot packs columns 0..inv_cap-1 in order.
    for (auto& layout : data.inv_layout) {
        layout.cols = 10;
        layout.rows = 1;
    }
    for (auto& belt : data.belts) belt.boxes = 4;

    auto add_type = [&](const std::string& code, int body0, int body1, const std::string& equiv1 = {},
                        const std::string& shoots = {}, bool beltable = false) {
        d2d::rules::ItemType row;
        row.body = { body0, body1 };
        row.equiv = { equiv1, {} };
        row.shoots = shoots;
        row.beltable = beltable;
        data.rules.types[code] = std::move(row);
    };
    add_type("weap", 4, 5);
    add_type("swor", 4, 5, "weap");
    add_type("shld", 4, 5);
    add_type("bow", 4, 5, "weap", "bowq");
    add_type("ring", 6, 7);
    add_type("hpot", 0, 0, "", "", true);
    add_type("fill", 0, 0);
    for (int slot : { 1, 2, 3, 8, 9, 10 }) add_type(std::format("ar{:02d}", slot), slot, slot);

    d2d::rules::ItemInfo filler_info;
    filler_info.type = "fill";
    filler_info.width = 1;
    filler_info.height = 1;
    data.rules.item_info["fil"] = std::move(filler_info);

    d2d::rules::ItemInfo potion_info;
    potion_info.type = "hpot";
    potion_info.width = 1;
    potion_info.height = 1;
    data.rules.item_info["hp1"] = std::move(potion_info);
    d2d::rules::ItemBase potion_base;
    potion_base.autobelt = true;
    data.rules.item_base["hp1"] = std::move(potion_base);
    return data;
}

auto make_item(d2d::game::GameData& data, const ItemSpec& spec, int& seq, bool on_player) -> d2d::d2s::Item {
    std::string code;
    if (spec.kind == kPotion) {
        code = "hp1";
    } else {
        code = std::format("x{:02d}", seq++);
        d2d::rules::ItemInfo info;
        info.type = type_for(spec.kind, spec.default_slot);
        info.width = 1;
        info.height = 1;
        info.req_str = spec.req_str;
        info.req_dex = spec.req_dex;
        info.two_handed = spec.kind == kBow;
        info.belt = -1;
        data.rules.item_info[code] = std::move(info);
    }

    d2d::d2s::Item item;
    item.id = spec.id;
    item.code = std::move(code);
    item.identified = true;
    item.quality = 2;
    if (on_player) {
        item.location = d2d::d2s::item_location::kEquipped;
        item.slot = spec.corpse_slot;
    } else if (spec.corpse_slot > 0) {
        item.location = d2d::d2s::item_location::kEquipped;
        item.slot = spec.corpse_slot;
    } else {
        item.location = d2d::d2s::item_location::kStored;
        item.panel = d2d::d2s::item_panel::kInventory;
        item.slot = 0;
    }
    if (spec.add_str != 0) item.props.push_back({ d2d::d2s::kStr, 0, spec.add_str });
    if (spec.add_dex != 0) item.props.push_back({ d2d::d2s::kDex, 0, spec.add_dex });
    return item;
}

void run_case(const Case& test_case) {
    auto data = build_data();
    int seq = 0;

    d2d::game::Level level;
    level.id = 1;
    d2d::game::World world(&data, -1, -1);
    world.level = &level;
    world.players.push_back(std::make_unique<d2d::game::World::Player>());
    world.actor = world.players.back().get();
    auto& character = world.actor->character;
    character.character_class = d2d::d2s::kSorceress;
    character.header.cls = d2d::d2s::kSorceress;
    character.stats.values[d2d::d2s::kLevel] = 50;
    character.stats.values[d2d::d2s::kStr] = test_case.base_str;
    character.stats.values[d2d::d2s::kDex] = test_case.base_dex;

    // Size the single-row inventory to inv_cap (or 1x1 with one filler when inv_cap == 0)
    // so free_spot packs columns 0..inv_cap-1 in order with no touching neighbor bias.
    for (auto& layout : data.inv_layout) {
        layout.cols = std::max(1, test_case.inv_cap);
        layout.rows = 1;
    }
    if (test_case.inv_cap == 0) {
        d2d::d2s::Item filler;
        filler.id = 9000;
        filler.code = "fil";
        filler.identified = true;
        filler.location = d2d::d2s::item_location::kStored;
        filler.panel = d2d::d2s::item_panel::kInventory;
        filler.column = 0;
        filler.row = 0;
        character.items.push_back(std::move(filler));
    }
    // Pre-fill belt boxes [belt_cap .. 3] so exactly belt_cap boxes (0..belt_cap-1) remain free.
    for (int box = test_case.belt_cap; box < 4; ++box) {
        d2d::d2s::Item pot;
        pot.id = 8000 + box;
        pot.code = "hp1";
        pot.identified = true;
        pot.location = d2d::d2s::item_location::kBelt;
        pot.column = box;
        character.items.push_back(std::move(pot));
    }
    for (const auto& worn : test_case.player_worn) character.items.push_back(make_item(data, worn, seq, true));

    d2d::game::World::Corpse corpse;
    corpse.level = world.level;
    for (const auto& citem : test_case.corpse_items) corpse.items.push_back(make_item(data, citem, seq, false));
    world.actor->corpses.push_back(std::move(corpse));

    world.take_corpse_items(0, 1000);

    const bool expected_emptied = test_case.ret != 0;
    if (world.actor->corpses.empty() != expected_emptied) {
        std::fprintf(stderr, "FAIL %s: corpses.empty()=%d expected=%d\n", test_case.name, int(world.actor->corpses.empty()), int(expected_emptied));
        assert(false);
    }

    for (const auto& exp : test_case.expected) {
        const auto player_count = std::ranges::count(character.items, exp.id, &d2d::d2s::Item::id);
        const auto corpse_count = world.actor->corpses.empty()
            ? 0
            : std::ranges::count(world.actor->corpses.front().items, exp.id, &d2d::d2s::Item::id);
        if (player_count + corpse_count != 1) {
            std::fprintf(stderr, "FAIL %s item %d: player_count=%td corpse_count=%td (expected total 1)\n", test_case.name, exp.id, player_count, corpse_count);
            assert(false);
        }
        const auto on_player = std::ranges::find(character.items, exp.id, &d2d::d2s::Item::id);
        int got_dest = -1;
        int got_val = 0;
        if (player_count == 1) {
            if (on_player->location == d2d::d2s::item_location::kEquipped) {
                got_dest = kEquipped;
                got_val = on_player->slot;
            } else if (on_player->location == d2d::d2s::item_location::kBelt) {
                got_dest = kBelt;
                got_val = on_player->column;
            } else if (on_player->location == d2d::d2s::item_location::kStored
                       && on_player->panel == d2d::d2s::item_panel::kInventory) {
                // free_spot packs 1x1 player inventory items right-to-left (cols - 1 .. 0, FUN_0063b340).
                assert(on_player->row == 0 && on_player->column >= 0 && on_player->column < test_case.inv_cap);
                got_dest = kInventory;
                got_val = (test_case.inv_cap - 1) - on_player->column;
            }
        } else {
            got_dest = kCorpse;
            got_val = 0;
        }
        if (got_dest != exp.dest || got_val != exp.slot_or_order) {
            std::fprintf(stderr, "FAIL %s item %d: got (%d, %d), expected (%d, %d)\n", test_case.name, exp.id, got_dest, got_val, exp.dest, exp.slot_or_order);
            assert(false);
        }
    }
}

}  // namespace

int main() try {
    const std::vector<Case> cases = {
#include "corpse_pickup_passes_cases.inc"
    };
    assert(!cases.empty());
    for (const auto& test_case : cases) run_case(test_case);
    std::printf("OK: %zu Game.exe FUN_00562f30 corpse pickup cases matched World::take_corpse_items\n", cases.size());
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "%s\n", error.what());
    return 1;
}
