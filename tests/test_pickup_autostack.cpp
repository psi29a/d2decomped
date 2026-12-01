// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// Auto-stack on pickup (FUN_0055d0d0 / FUN_0063c2f0 / FUN_0063c200 /
// FUN_0062c850 / FUN_006295b0): differential check of rules::pick_up and
// rules::stacks_with against frozen Game.exe outcomes from
// tools/emu/pickup_autostack.py --inc.

#include <d2s_items.hpp>
#include <item_price.hpp>
#include <rules.hpp>
#include <wear.hpp>

#include <algorithm>
#include <array>
#include <cassert>
#include <cstdio>
#include <exception>
#include <string>
#include <utility>
#include <vector>

namespace {

struct ItemSpec {
    int id = 0;
    int class_id = 0;
    int quality = 2;
    int qsub = 0;
    int ethereal = 0;
    int sockets = 0;
    int extra_stack = 0;
    int qty = 0;
    int dur = 0;
    std::array<int, 6> dmg{};
};

struct ExpectedItem {
    int id = 0;
    int qty = 0;
    int dur = 0;
};

struct Case {
    const char* name = "";
    int absorbed = 0;
    int rem_qty = 0;
    std::vector<ItemSpec> equipped;
    std::vector<ItemSpec> inventory;
    ItemSpec ground;
    std::vector<ExpectedItem> expected_eq;
    std::vector<ExpectedItem> expected_inv;
};

auto code_for(int class_id) -> std::string {
    switch (class_id) {
    case 1: return "aqv";
    case 2: return "cqv";
    case 3: return "key";
    case 4:
    default: return "jav";
    }
}

auto build_tables() -> d2d::rules::Tables {
    d2d::rules::Tables tables;

    auto add_type = [&](const std::string& name, const std::string& quiver, bool autostack) {
        d2d::rules::ItemType row;
        row.quiver = quiver;
        row.autostack = autostack;
        if (!quiver.empty()) row.body = { 4, 5 };
        tables.types[name] = std::move(row);
    };
    add_type("bowq", "bow", true);
    add_type("xboq", "xbow", true);
    add_type("key", "", true);
    add_type("jave", "", true);

    auto add_item = [&](const std::string& code, const std::string& type, int max_stack, bool has_dur) {
        d2d::rules::ItemInfo info;
        info.type = type;
        info.width = 1;
        info.height = 1;
        tables.item_info[code] = std::move(info);

        d2d::rules::ItemBase base;
        base.stackable = true;
        base.max_stack = max_stack;
        base.no_durability = !has_dur;
        base.durability = has_dur ? 20 : 0;
        tables.item_base[code] = std::move(base);
    };
    add_item("aqv", "bowq", 350, false);
    add_item("cqv", "xboq", 250, false);
    add_item("key", "key", 12, false);
    add_item("jav", "jave", 60, true);
    return tables;
}

auto make_item(const ItemSpec& spec, int location, int slot_or_col) -> d2d::d2s::Item {
    using namespace d2d::d2s;
    Item item;
    item.id = spec.id;
    item.code = code_for(spec.class_id);
    item.identified = true;
    item.quality = spec.quality;
    item.qsub = spec.qsub;
    item.ethereal = spec.ethereal != 0;
    item.sockets = spec.sockets;
    item.quantity = spec.qty;
    item.durability = spec.dur;
    item.max_durability = spec.dur > 0 ? 20 : 0;
    item.location = location;
    if (location == item_location::kEquipped) {
        item.slot = slot_or_col;
    } else if (location == item_location::kStored) {
        item.panel = item_panel::kInventory;
        item.column = slot_or_col;
        item.row = 0;
    }
    if (spec.extra_stack != 0) item.props.push_back({ d2d::rules::kExtraStack, 0, spec.extra_stack });
    static constexpr std::array<int, 6> kDmgStats{
        kMinDamage, kMaxDamage, kSecondaryMinDamage, kSecondaryMaxDamage, kThrowMinDamage, kThrowMaxDamage,
    };
    for (std::size_t idx = 0; idx < kDmgStats.size(); ++idx)
        if (spec.dmg[idx] != 0) item.props.push_back({ kDmgStats[idx], 0, spec.dmg[idx] });
    return item;
}

void run_case(const d2d::rules::Tables& tables, const Case& test_case) {
    using namespace d2d::d2s;
    std::vector<Item> items;
    int eq_slot = body_location::kLeftArm;
    for (const auto& spec : test_case.equipped) {
        items.push_back(make_item(spec, item_location::kEquipped, eq_slot));
        eq_slot = eq_slot == body_location::kLeftArm ? body_location::kLeftArmSwitch : body_location::kRightArmSwitch;
    }
    int inv_col = 0;
    for (const auto& spec : test_case.inventory) items.push_back(make_item(spec, item_location::kStored, inv_col++));

    Item ground = make_item(test_case.ground, item_location::kStored, 0);
    // Use a 0x0 grid so unabsorbed remainders stop right after FUN_0055d0d0's stacking pass.
    const auto result = d2d::rules::pick_up(tables, items, ground, 0, 0, 0);

    const bool expected_gone = test_case.absorbed != 0;
    const bool got_gone = result == d2d::rules::Pickup::kGone;
    if (got_gone != expected_gone || ground.quantity != test_case.rem_qty) {
        std::fprintf(stderr, "FAIL %s: gone=%d (exp %d), rem_qty=%d (exp %d)\n", test_case.name, int(got_gone), int(expected_gone), ground.quantity, test_case.rem_qty);
        assert(false);
    }

    auto verify = [&](const std::vector<ExpectedItem>& expected, int location) {
        for (const auto& exp : expected) {
            const auto found = std::ranges::find(items, exp.id, &Item::id);
            assert(found != items.end() && found->location == location);
            if (found->quantity != exp.qty || found->durability != exp.dur) {
                std::fprintf(stderr, "FAIL %s item %d: got (qty=%d, dur=%d), expected (qty=%d, dur=%d)\n",
                             test_case.name, exp.id, found->quantity, found->durability, exp.qty, exp.dur);
                assert(false);
            }
        }
    };
    verify(test_case.expected_eq, item_location::kEquipped);
    verify(test_case.expected_inv, item_location::kStored);
}

void check_switch_quiver_and_overflow_placement(const d2d::rules::Tables& tables) {
    using namespace d2d::d2s;
    // Weapon-switch quiver (slot 12, grid 0 in FUN_0063bdb0 / FUN_0063c2f0) refills first;
    // overflow goes into a fresh inventory stack when grid space is available.
    std::vector<Item> items;
    items.push_back(make_item({ 1, 1, 2, 0, 0, 0, 0, 340, 0, {} }, item_location::kEquipped, body_location::kLeftArmSwitch));

    Item ground = make_item({ 9, 1, 2, 0, 0, 0, 0, 35, 0, {} }, item_location::kStored, 0);
    const auto result = d2d::rules::pick_up(tables, items, ground, 10, 4, 4);
    assert(result == d2d::rules::Pickup::kGone);
    assert(items.size() == 2);
    assert(items[0].location == item_location::kEquipped && items[0].slot == body_location::kLeftArmSwitch && items[0].quantity == 350);
    assert(items[1].location == item_location::kStored && items[1].panel == item_panel::kInventory && items[1].quantity == 25);
}

}  // namespace

int main() try {
    const auto tables = build_tables();
    const std::vector<Case> cases = {
#include "pickup_autostack_cases.inc"
    };
    assert(!cases.empty());
    for (const auto& test_case : cases) run_case(tables, test_case);
    check_switch_quiver_and_overflow_placement(tables);
    std::printf("OK: %zu Game.exe FUN_0055d0d0/62c850/6295b0 auto-stack cases matched rules::pick_up\n", cases.size());
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "%s\n", error.what());
    return 1;
}
