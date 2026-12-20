// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// Store rules over hand-made tables: prices, buy/sell gold, placement, stock.
#include <d2s.hpp>
#include <d2s_items.hpp>
#include <drink.hpp>
#include <hire.hpp>
#include <item_gen.hpp>
#include <item_price.hpp>
#include <monster_ids.hpp>
#include <points.hpp>
#include <rules.hpp>
#include <vendor.hpp>
#include <wear.hpp>

#include <algorithm>
#include <array>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <optional>
#include <span>
#include <utility>
#include <vector>

using namespace d2d::rules;
using d2d::d2s::Item;
using d2d::d2s::kGold;
using d2d::d2s::kGoldBank;
using d2d::d2s::kLevel;

static Item item(const char* code, int quality = 2) {
    Item item;
    item.code = code;
    item.quality = quality;
    item.identified = true;
    return item;
}

int main() try {
    {   // FUN_0056bd10's pick: the next id up, else the lowest up to the last (itself too).
        const std::array ids{ 7, 3, 12, 5 };
        assert(ring_pick(ids, 5) == 7 && ring_pick(ids, 7) == 12 && ring_pick(ids, 12) == 3 && ring_pick(ids, 2) == 3);
        const std::array alone{ 4 };
        assert(ring_pick(alone, 4) == 4 && ring_pick(std::span<const int>{}, 4) == -1);
    }
    Tables tables;
    tables.item_info["hax"] = { .width = 2, .height = 3, .kind = 2 };   // weapon: store tab 1
    tables.item_info["cap"] = { .width = 2, .height = 2, .kind = 1 };   // armour: tab 0
    tables.item_info["wall"] = { .width = 10, .height = 10, .kind = 2 };
    tables.item_info["inv"] = { .width = 10, .height = 4 };             // fills the whole inventory
    tables.item_base["hax"] = { .cost = 1000 };
    tables.item_base["big"] = { .cost = 100000 };
    tables.item_base["gem"] = { .cost = 200 };
    tables.item_base["key"] = { .cost = 10, .stackable = true };
    tables.item_info["tbk"] = { .type = "book" };
    tables.item_base["tbk"] = { .cost = 250, .stackable = true };
    tables.book_charge_cost["tbk"] = 50;
    tables.item_info["aqv"] = { .type = "bowq" };
    tables.item_base["aqv"] = { .cost = 256, .stackable = true };
    tables.prefix_cost = { { 0, 0 }, { 1024, 100 } };           // row 0 = none
    NpcPrice charsi;
    charsi.sell = 256;
    charsi.max_buy = { 5000, 10000, 20000 };
    charsi.qflag[0] = 1; charsi.qbuy[0] = 512; charsi.qsell[0] = 1024;
    tables.npc_prices["Charsi"] = charsi;
    const d2d::d2s::Header header;

    // Prices.
    assert(item_price(tables, item("hax"), "Charsi", false, header) == 1000);
    assert(item_price(tables, item("hax", 1), "Charsi", false, header) == 500);        // low quality: half off
    Item magic = item("hax", 4); magic.prefix = 1;
    assert(item_price(tables, magic, "Charsi", false, header) == 2100);                // + 1024/1024 x base + 100
    tables.automagic_cost = { { 0, 0 }, { 512, 10 } };
    Item automod = item("hax", 2); automod.class_affix = 2;                            // FUN_0062efb0: AutoMagic row 1
    assert(item_price(tables, automod, "Charsi", false, header) == 1510);              // + 512/1024 x base + 10, any quality
    automod.quality = 1;
    assert(item_price(tables, automod, "Charsi", false, header) == 500);               // low quality's half replaces it
    Item unid_magic = magic; unid_magic.identified = false;
    assert(item_price(tables, unid_magic, "Charsi", false, header) == 1000);              // unidentified: no quality extras
    Item cracked = item("hax", 1); cracked.identified = false;
    assert(item_price(tables, cracked, "Charsi", true, header) == 250);                // nor the low quality half
    assert(item_price(tables, item("hax"), "Charsi", true, header) == 250);            // sell mult 256/1024
    Item eth = item("hax"); eth.ethereal = true;
    assert(item_price(tables, eth, "Charsi", true, header) == 62);                     // ethereal sells for a quarter
    tables.item_base["hax"].durability = 40;
    eth.max_durability = 40;
    assert(item_price(tables, eth, "Charsi", true, header) == 1);                      // worn to 0: nothing, the minimum 1
    eth.durability = 1;
    assert(item_price(tables, eth, "Charsi", true, header) == 62);
    tables.item_base["hax"].durability = 0;
    assert(item_price(tables, item("big"), "Charsi", true, header) == 5000);           // capped at max_buy (normal)
    Item socketed = item("hax"); socketed.socketed_items = { item("gem") };
    assert(item_price(tables, socketed, "Charsi", false, header) == 1100);             // + half each socketed item
    Item three = item("hax"); three.quantity = 3;
    assert(item_price(tables, three, "Charsi", false, header) == 3000);                // non-stackable x quantity
    Item keys = item("key"); keys.quantity = 3;
    assert(item_price(tables, keys, "Charsi", false, header) == 30);                   // stackables x quantity too
    Item tome = item("tbk");
    tome.quantity = 4;
    assert(item_price(tables, tome, "Nobody", false, header) == 450);                  // cost 250 + 4 scrolls x CostPerCharge 50
    assert(item_price(tables, tome, "Nobody", true, header) == 450);                   // the same base when sold
    assert(item_price(tables, item("tbk"), "Nobody", false, header) == 300);           // no quantity read: counts as 1
    Item arrows = item("aqv");
    arrows.quantity = 350;
    assert(item_price(tables, arrows, "Nobody", false, header) == 87);                 // cost x quantity / 1024
    {   // Stat and staff mod costs (FUN_00628e70, FUN_0062edd0; tools/emu/price_oracle.py).
        tables.stat_cost.resize(108);
        tables.stat_cost[0] = { .mul = 55, .add = 125 };                       // strength
        tables.stat_cost[97] = { .mul = 327, .add = 181, .encode = 1 };       // a skill: Skills.txt's cost instead
        tables.skill_costs.resize(6);
        tables.skill_costs[5] = { 256, 100 };
        Item superior = item("hax", 3); superior.props = { { 0, 0, 4 }, { 0, 0, 6 }, { 97, 5, 2 } };
        assert(item_price(tables, superior, "Nobody", false, header) == 1000 + 662 + 600);    // strength 10 once: 55 x 1000 x 10 / 1024 + 125
        assert(item_price(tables, superior, "Nobody", true, header) == 1000 + 662 + 225);     // a sale's skill term / 4096
        Item plain = superior; plain.quality = 2;
        assert(item_price(tables, plain, "Nobody", false, header) == 1000);                   // a normal item's stats cost nothing
        Item holder = item("hax", 3); holder.props = { { 0, 0, 4 } };
        Item filled = item("gem"); filled.props = { { 0, 0, 6 } };
        holder.socketed_items = { filled };
        assert(item_price(tables, holder, "Nobody", false, header) == 1000 + 662 + 100);      // the socket's strength 6 joins the 4: 10 once, + half the gem
        Item staff = item("hax"); staff.props = { { 107, 5, 2 } };
        assert(item_price(tables, staff, "Nobody", false, header) == 1000 + 3 * 350);         // (2 x 2 - 1) x (256 x 1000 / 1024 + 100)
        assert(item_price(tables, staff, "Nobody", true, header) == 1000 + 3 * 162);
        tables.stat_cost.clear(); tables.skill_costs.clear();
    }
    assert(item_price(tables, item("nothing"), "Charsi", false, header) == 1);         // never below 1
    assert(item_price(tables, item("hax"), "Nobody", true, header) == 1000);           // no npc.txt row: unscaled
    d2d::d2s::Header quest = header;
    quest.quests[0][2] = 1;                                                  // quest 1, bit 0 (normal)
    assert(item_price(tables, item("hax"), "Charsi", false, quest) == 500);       // qbuy 512/1024
    // An armor's base is cost x its defence / maxac (FUN_0062efb0 at 0062f0f2).
    tables.types["armo"] = {};
    tables.types["helm"] = { .equiv = { "armo", "" } };
    tables.item_info["hlm"] = { .type = "helm", .kind = 1 };
    tables.item_base["hlm"] = { .minac = 10, .maxac = 20, .cost = 1000 };
    Item helm = item("hlm"); helm.defense = 15;
    assert(item_price(tables, helm, "Charsi", false, header) == 750 && item_price(tables, helm, "Charsi", true, header) == 187);
    // A class item (ItemTypes Class) sells for a quarter (FUN_0062c060); buying is the full price.
    tables.types["wand"] = { .cls = "nec" };
    tables.item_info["wnd"] = { .type = "wand", .kind = 2 };
    tables.item_base["wnd"] = { .cost = 1000 };
    assert(item_price(tables, item("wnd"), "Charsi", false, header) == 1000 && item_price(tables, item("wnd"), "Charsi", true, header) == 62);
    Item eth_wand = item("wnd"); eth_wand.ethereal = true;
    assert(item_price(tables, eth_wand, "Charsi", true, header) == 15);                // and ethereal: a sixteenth

    // Placement: column-first, weapons spill from tab 1 to 2, armour doesn't.
    Store store;
    assert(store_place(tables, store, 1, item("hax")) && store_place(tables, store, 1, item("hax")));
    assert(store.tabs[1][0].column == 0 && store.tabs[1][0].row == 0);
    assert(store.tabs[1][1].column == 0 && store.tabs[1][1].row == 3);
    Store full;
    full.tabs[1] = { item("wall") };
    full.tabs[0] = { item("wall") };
    assert(store_place(tables, full, 1, item("hax")) && full.tabs[2].size() == 1);
    assert(!store_place(tables, full, 0, item("cap")));
    assert(store_tab_for(tables, "cap") == 0 && store_tab_for(tables, "hax") == 1 && store_tab_for(tables, "gem") == 3);

    // The spot a grid gives an item (FUN_0063b850): 1-high items from the
    // right column, a store's first fit from the top (FUN_0063b540), a
    // player's best fit from the bottom (FUN_0063b490, FUN_0063b340: the
    // first of the most sides touching); the rest a player's row by row
    // (FUN_0063b620), the most touching first.
    {
        const std::vector<const Item*> none;
        assert(free_spot(tables, none, 10, 4, 1, 1, false) == std::pair(9, 0));
        assert(free_spot(tables, none, 10, 4, 1, 1, true) == std::pair(9, 3));
        Item corner = item("cap");
        corner.column = 8; corner.row = 0;                        // 2 x 2 at the top right
        const std::vector<const Item*> one{ &corner };
        assert(free_spot(tables, one, 10, 4, 1, 1, true) == std::pair(9, 3));     // 2 touching: no better below the cap
        assert(free_spot(tables, one, 10, 4, 2, 2, true) == std::pair(8, 2));     // under it: 6 of 8 sides
        assert(free_spot(tables, one, 10, 4, 2, 2, false) == std::pair(0, 0));    // first fit: the left column
        tables.item_info["post"] = { .width = 1, .height = 4 };
        Item hole_left = item("post"), hole_right = item("post");
        hole_left.column = 0; hole_left.row = 0;
        hole_right.column = 2; hole_right.row = 0;
        const std::vector<const Item*> slot{ &hole_left, &hole_right };
        assert(free_spot(tables, slot, 10, 4, 1, 4, true) == std::pair(1, 0));    // between two posts: all 10 sides, 0xff
    }

    // A stock (as rules::store_fill / game::open_store lay it): Charsi (hcIdx
    // 0x9a) is vendor 2; perm items stay after a buy. The store level caps in Normal.
    assert(vendor_index(0x9a) == 2 && vendor_index(1) == -1);
    assert(store_level(1, 0, 0) == 6 && store_level(30, 0, 0) == 12 && store_level(30, 1, 0) == 20 && store_level(30, 0, 1) == 35);
    Rng rng{ 1 };
    Store shop;
    shop.vendor = 2; shop.npc_id = "Charsi"; shop.hc_idx = 0x9a; shop.perm = { "key" }; shop.tab = 1;
    assert(store_place(tables, shop, 1, item("hax")) && store_place(tables, shop, 1, item("hax")) && store_place(tables, shop, 3, item("key")));

    // Buying: carried gold first, then the stash.
    std::vector<Item> inv;
    d2d::d2s::Stats stats;
    stats.values[kGold] = 300; stats.values[kGoldBank] = 1000; stats.values[kLevel] = 1;
    assert(store_buy(tables, shop, 0, inv, stats) == Trade::done);
    assert(stats.get(kGold) == 0 && stats.get(kGoldBank) == 300);
    assert(inv.size() == 1 && inv[0].panel == 1 && shop.tabs[1].size() == 1);
    assert(store_buy(tables, shop, 0, inv, stats) == Trade::no_gold);              // can't afford: nothing changes
    assert(stats.get(kGoldBank) == 300 && inv.size() == 1);
    shop.tab = 3;
    assert(store_buy(tables, shop, 0, inv, stats) == Trade::done && shop.tabs[3].size() == 1);   // perm: still stocked
    std::vector<Item> packed = { item("inv") };
    packed[0].panel = 1;
    shop.tab = 1;
    stats.values[kGoldBank] = 100000;
    assert(store_buy(tables, shop, 0, packed, stats) == Trade::no_room && stats.get(kGoldBank) == 100000);   // no room

    // Selling (FUN_00579510): gold up to clvl x 10000, the rest handed back to
    // drop (FUN_0055b060); the item joins the stock, a perm one doesn't.
    stats.values[kGold] = 9900;
    const int axe_price = item_price(tables, inv[0], shop.npc_id, true, shop.header);
    assert(store_sell(tables, shop, 0, inv, stats) == 9900 + axe_price - 10000);
    assert(stats.get(kGold) == 10000);
    assert(inv.size() == 1 && shop.tabs[1].size() == 2);
    const auto stocked_keys = shop.tabs[3].size();
    assert(store_sell(tables, shop, 0, inv, stats) >= 0 && inv.empty() && shop.tabs[3].size() == stocked_keys);   // the key: perm
    // Not restocked: one with a socket filled (FUN_0055f590), or sold while gambling (proxy +4).
    for (const bool gambling : { false, true }) {
        std::vector<Item> sold = { item("hax") };
        if (!gambling) sold[0].socketed_items.push_back(item("gcv"));
        shop.gamble = gambling;
        const auto stocked = shop.tabs[1].size();
        assert(store_sell(tables, shop, 0, sold, stats) >= 0 && sold.empty() && shop.tabs[1].size() == stocked);
    }
    shop.gamble = false;
    // A vendor buys none with flag 0x1000, no quest item, nothing of type ques (FUN_0062a130).
    assert(sellable(tables, item("hax")));
    Item serviced = item("hax");
    serviced.flags |= kItemNoService;
    assert(!sellable(tables, serviced));
    tables.item_base["leg"].quest = true;
    tables.item_info["bks"].type = "ques";
    assert(!sellable(tables, item("leg")) && !sellable(tables, item("bks")));

    // The item cursor.
    Tables cursor_tables;
    cursor_tables.types["weap"] = {};
    cursor_tables.types["mele"] = { .equiv = { "weap", "" } };
    cursor_tables.types["swor"] = { .equiv = { "mele", "" }, .body = { 4, 5 } };
    cursor_tables.types["axe"]  = { .equiv = { "mele", "" }, .body = { 4, 5 } };
    cursor_tables.types["shld"] = {};
    cursor_tables.types["shie"] = { .equiv = { "shld", "" }, .body = { 4, 5 } };
    cursor_tables.types["misl"] = {};
    cursor_tables.types["bowq"] = { .equiv = { "misl", "" }, .body = { 4, 5 }, .quiver = "bow" };
    cursor_tables.types["xboq"] = { .equiv = { "misl", "" }, .body = { 4, 5 }, .quiver = "xbow" };
    cursor_tables.types["bow"]  = { .equiv = { "weap", "" }, .body = { 4, 5 }, .shoots = "bowq" };
    cursor_tables.types["xbow"] = { .equiv = { "weap", "" }, .body = { 4, 5 }, .shoots = "xboq" };
    cursor_tables.types["staf"] = { .equiv = { "weap", "" }, .body = { 4, 5 } };
    cursor_tables.types["clas"] = {};
    cursor_tables.types["amaz"] = { .equiv = { "clas", "" }, .cls = "ama" };
    cursor_tables.types["abow"] = { .equiv = { "bow", "amaz" }, .body = { 4, 5 }, .shoots = "bowq" };
    cursor_tables.types["helm"] = { .body = { 1, 1 } };
    cursor_tables.types["poti"] = { .beltable = true };
    cursor_tables.types["hpot"] = { .equiv = { "poti", "" } };
    cursor_tables.item_info["ssd"] = { .width = 1, .height = 3, .type = "swor", .kind = 2, .req_str = 25 };
    cursor_tables.item_info["2hs"] = { .width = 2, .height = 4, .type = "swor", .kind = 2, .two_handed = true, .one_or_two = true };
    cursor_tables.item_info["2ax"] = { .width = 2, .height = 3, .type = "axe", .kind = 2, .two_handed = true };
    cursor_tables.item_info["buc"] = { .width = 2, .height = 2, .type = "shie", .kind = 1 };
    cursor_tables.item_info["aqv"] = { .width = 1, .height = 3, .type = "bowq" };
    cursor_tables.item_info["cqv"] = { .width = 1, .height = 3, .type = "xboq" };
    cursor_tables.item_info["sst"] = { .width = 1, .height = 3, .type = "staf", .kind = 2, .two_handed = true };
    cursor_tables.item_info["sbw"] = { .width = 2, .height = 3, .type = "bow", .kind = 2, .two_handed = true };
    cursor_tables.item_info["am1"] = { .width = 2, .height = 4, .type = "abow", .kind = 2, .two_handed = true };
    cursor_tables.item_info["cap"] = { .width = 2, .height = 2, .type = "helm", .kind = 1, .req_lvl = 5 };
    cursor_tables.item_info["hp1"] = { .type = "hpot" };
    cursor_tables.item_info["box"] = { .width = 2, .height = 2 };
    const Wearer sorc{ .cls = d2d::d2s::kSorceress, .str = 30, .dex = 30, .lvl = 10 };
    const Wearer barb{ .cls = d2d::d2s::kBarbarian, .str = 30, .dex = 30, .lvl = 10 };
    auto item_at = [](const std::vector<Item>& items, int loc, int slot) -> const Item* {
        for (const auto& x : items) if (x.location == loc && x.slot == slot) return &x;
        return nullptr;
    };
    auto stored = [](const char* code, int panel, int col, int row) {
        Item stored_item = item(code); stored_item.location = 0; stored_item.panel = panel; stored_item.column = col; stored_item.row = row; return stored_item;
    };

    {   // The pickup's auto-equip (FUN_0055d710): an empty slot it can go in, with what's in the other hand.
        auto worn = [](const char* code, int slot) { Item worn_item = item(code); worn_item.location = 1; worn_item.slot = slot; return worn_item; };
        auto ground = [](const char* code) { Item ground_item = item(code); ground_item.location = 3; return ground_item; };
        std::vector<Item> body;
        Item picked = ground("ssd");
        assert(pick_up(cursor_tables, body, picked, 10, 4, 4, &sorc) == Pickup::kGone && body.back().location == 1 && body.back().slot == 4);   // both hands empty: BodyLoc1
        picked = ground("buc");
        assert(pick_up(cursor_tables, body, picked, 10, 4, 4, &sorc) == Pickup::kGone && body.back().slot == 5);       // a shield beside the sword
        std::vector<Item> two_hands{ worn("2ax", 4) };
        picked = ground("buc");
        assert(auto_equip_slot(cursor_tables, two_hands, picked, sorc) == -1);                                          // not beside a two-hander
        std::vector<Item> bow_hands{ worn("sbw", 4) };
        assert(auto_equip_slot(cursor_tables, bow_hands, ground("aqv"), sorc) == 5 && auto_equip_slot(cursor_tables, bow_hands, ground("cqv"), sorc) == -1);
        assert(auto_equip_slot(cursor_tables, {}, ground("aqv"), sorc) == -1);                                          // ammunition needs its bow
        Item unknown = ground("cap"); unknown.identified = false;
        assert(auto_equip_slot(cursor_tables, {}, ground("cap"), sorc) == 1 && auto_equip_slot(cursor_tables, {}, unknown, sorc) == -1);
        const Wearer weak{ .cls = d2d::d2s::kSorceress, .str = 10, .dex = 30, .lvl = 10 };
        assert(auto_equip_slot(cursor_tables, {}, ground("ssd"), weak) == -1);                                          // strength 25 needed
        std::vector<Item> sword{ worn("ssd", 4) };
        assert(auto_equip_slot(cursor_tables, sword, ground("ssd"), sorc) == -1 && auto_equip_slot(cursor_tables, sword, ground("ssd"), barb) == 5);
    }
    {   // Stacks (FUN_0062c850): same code, quality, ethereal; none magic or socketed.
        Item knives = item("tkf"), other = item("tkf");
        assert(stacks_with(knives, other));
        other.ethereal = true; assert(!stacks_with(knives, other));
        other = item("tkf"); other.quality = 4; knives.quality = 4; assert(!stacks_with(knives, other));
        knives = item("tkf"); other = item("tkf"); other.quality = 3; assert(!stacks_with(knives, other));
        other.quality = 2; other.sockets = 1; assert(!stacks_with(knives, other));
    }
    // Grid: place, swap one, refuse two, stay in bounds, no cube in the cube.
    std::vector<Item> items = { stored("buc", 1, 0, 0), stored("buc", 1, 2, 0) };
    std::optional<Item> held;
    assert(pick_up(items, held, 0) && held->code == "buc" && items.size() == 1);
    assert(!pick_up(items, held, 0));                                            // one at a time
    assert(put_in_grid(cursor_tables, items, held, 1, 10, 4, 4, 2) && !held && items.back().column == 4 && items.back().row == 2);
    held = item("2hs");
    assert(!put_in_grid(cursor_tables, items, held, 1, 10, 4, 3, 0));                       // would cover two items
    assert(!put_in_grid(cursor_tables, items, held, 1, 10, 4, 9, 0));                       // off the right edge
    assert(put_in_grid(cursor_tables, items, held, 1, 10, 4, 4, 0) && held && held->code == "buc");   // swaps with (4,2)
    held = item("box");
    assert(!put_in_grid(cursor_tables, items, held, 4, 3, 4, 0, 0) && put_in_grid(cursor_tables, items, held, 5, 6, 8, 0, 0));

    {   // FUN_0062eaf0: requirements -20 % (stat 91) and an ethereal item's 10 less; no strength meets nothing.
        ItemInfo info; info.req_str = 100; info.req_dex = 50;
        Item gear = item("xxx"); gear.props = { { .stat = 91, .value = -20 } };
        assert(meets_stats(info, gear, 80, 40, 1) && !meets_stats(info, gear, 79, 40, 1) && !meets_stats(info, gear, 80, 39, 1));
        gear.ethereal = true;
        assert(meets_stats(info, gear, 70, 30, 1) && !meets_stats(info, gear, 69, 30, 1) && !meets_stats(ItemInfo{}, gear, 0, 30, 1));
        // A socketed jewel's -15 % counts too (FUN_00625500: the full stat list).
        Item holder = item("xxx");
        Item jewel = item("jew"); jewel.props = { { .stat = 91, .value = -15 } };
        holder.socketed_items = { jewel };
        const Tables no_gems;
        assert(!meets_stats(info, holder, 85, 43, 1) && meets_stats(info, holder, 85, 43, 1, -1, &no_gems)
               && !meets_stats(info, holder, 84, 43, 1, -1, &no_gems));
    }
    // Equipping: slot, class and requirement checks, swaps.
    std::vector<Item> empty;
    held = item("cap");
    assert(!equip(cursor_tables, empty, held, 3, sorc));                                     // not a torso item
    assert(!equip(cursor_tables, empty, held, 1, Wearer{ .cls = d2d::d2s::kSorceress, .lvl = 4 }));             // level 5 needed
    held->identified = false;
    assert(!equip(cursor_tables, empty, held, 1, sorc));                                     // unidentified (FUN_0062eaf0)
    held->identified = true;
    assert(equip(cursor_tables, empty, held, 1, sorc) && !held && item_at(empty, 1, 1));
    held = item("ssd");
    assert(!equip(cursor_tables, empty, held, 4, Wearer{ .cls = d2d::d2s::kSorceress, .str = 10 }));            // 25 strength needed
    assert(equip(cursor_tables, empty, held, 4, sorc));
    held = item("buc");
    assert(equip(cursor_tables, empty, held, 5, sorc) && !held);                             // sword + shield
    held = item("am1");
    assert(!equip(cursor_tables, empty, held, 4, sorc));                                     // Amazon-only bow
    held = item("2ax");
    assert(!equip(cursor_tables, empty, held, 4, sorc));                                     // both hands full, no inventory: code 0
    {   // Code 7 (C->S 0x1e, FUN_00561220): the shield to the inventory, the sword to the cursor.
        auto both = empty;
        std::optional<Item> two_hander = item("2ax");
        assert(equip(cursor_tables, both, two_hander, 4, sorc, -1, 10, 4) && two_hander && two_hander->code == "ssd");
        const auto shield = std::ranges::find(both, std::string("buc"), &Item::code);
        assert(shield != both.end() && shield->location == d2d::d2s::item_location::kStored && shield->panel == d2d::d2s::item_panel::kInventory);
        assert(item_at(both, 1, 4) && item_at(both, 1, 4)->code == "2ax" && !item_at(both, 1, 5));
        auto no_room = empty;
        cursor_tables.item_info["fil"] = { .width = 10, .height = 4 };
        Item filler = item("fil");
        filler.location = d2d::d2s::item_location::kStored; filler.panel = d2d::d2s::item_panel::kInventory;
        no_room.push_back(filler);
        two_hander = item("2ax");
        assert(!equip(cursor_tables, no_room, two_hander, 4, sorc, -1, 10, 4) && two_hander->code == "2ax");   // no room: refused
    }
    std::erase_if(empty, [](const Item& x) { return x.code == "buc"; });
    assert(equip(cursor_tables, empty, held, 4, sorc) && held && held->code == "ssd");       // two-hander swaps the sword out
    {   // Code 4: the empty left hand beside the two-hander gives the two-hander.
        auto two_handed = empty;
        two_handed.back().id = 77;
        assert(item_at(two_handed, 1, 4)->code == "2ax" && two_hander_beside(cursor_tables, two_handed, 5) == 77);
        assert(two_hander_beside(cursor_tables, two_handed, 4) == -1 && two_hander_beside(cursor_tables, two_handed, 1) == -1);
    }
    held = item("buc");
    assert(equip(cursor_tables, empty, held, 5, sorc) && held && held->code == "2ax");       // a shield displaces the two-hander
    held.reset();
    std::vector<Item> dual;
    held = item("ssd");
    assert(equip(cursor_tables, dual, held, 4, sorc));
    held = item("ssd");
    assert(equip(cursor_tables, dual, held, 5, sorc) && held && item_at(dual, 1, 5) && !item_at(dual, 1, 4));   // no dual wield: swaps
    held = item("ssd");
    assert(equip(cursor_tables, dual, held, 4, barb) && !held && item_at(dual, 1, 4) && item_at(dual, 1, 5));    // a Barbarian dual-wields
    std::vector<Item> barb2h;
    held = item("2hs");
    assert(equip(cursor_tables, barb2h, held, 4, barb));
    held = item("buc");
    assert(equip(cursor_tables, barb2h, held, 5, barb) && !held);                        // 1or2handed: one hand for him
    std::vector<Item> archer;
    held = item("sbw");
    assert(equip(cursor_tables, archer, held, 4, sorc));
    held = item("aqv");
    assert(equip(cursor_tables, archer, held, 5, sorc) && !held);                        // a quiver goes with a bow
    held = item("cqv");
    assert(!equip(cursor_tables, archer, held, 5, sorc) && held);                         // bolts aren't a bow's: the arrows and the bow would both come off
    {   // Code 6 (C->S 0x21, FUN_0055e7c0 -> FUN_0055e590): a stack onto its kind in a hand.
        cursor_tables.types["jave"] = { .equiv = { "weap", "" }, .body = { 4, 5 } };
        cursor_tables.item_info["jav"] = { .width = 1, .height = 3, .type = "jave", .kind = 2 };
        cursor_tables.item_base["jav"] = { .stackable = true, .durability = 20, .max_stack = 60 };
        std::vector<Item> thrower;
        held = item("jav"); held->quantity = 40; held->durability = 20; held->max_durability = 20;
        assert(equip(cursor_tables, thrower, held, 4, sorc) && !held);
        held = item("jav"); held->quantity = 30; held->durability = 20; held->max_durability = 20;
        assert(equip(cursor_tables, thrower, held, 4, sorc) && held && held->quantity == 10 && item_at(thrower, 1, 4)->quantity == 60);   // past its most: the rest stays held
        thrower[0].quantity = 30;
        held->quantity = 20; held->durability = 5;
        assert(equip(cursor_tables, thrower, held, 4, sorc) && !held && thrower.size() == 1);
        assert(thrower[0].quantity == 50 && thrower[0].durability == 5);                     // all of it, the lower durability
        held = item("jav"); held->quantity = 5; held->quality = 3;
        assert(equip(cursor_tables, thrower, held, 4, sorc) && held && held->quality == 2);   // superior isn't normal: swapped, not stacked
    }
    {   // FUN_006233a0: an item put on first keeps the weapon wielded then (the player's +0x90).
        std::vector<Item> hands;
        int kept = 0;
        held = item("ssd"); held->id = 7;
        assert(equip(cursor_tables, hands, held, 4, sorc, -1, 0, 0, &kept) && kept == 0);               // code 1, none wielded: as it was
        held = item("jav"); held->id = 8; held->quantity = 10; held->durability = 20; held->max_durability = 20;
        assert(equip(cursor_tables, hands, held, 4, sorc, -1, 0, 0, &kept) && kept == 7 && held->id == 7);   // code 5 (FUN_00560f00): the sword
        held = item("jav"); held->id = 9; held->quantity = 5; held->durability = 20; held->max_durability = 20;
        kept = 0;
        assert(equip(cursor_tables, hands, held, 4, sorc, -1, 0, 0, &kept) && !held && kept == 0);       // code 6, a stack joined: nothing kept
        held = item("buc"); held->id = 10;
        assert(equip(cursor_tables, hands, held, 5, sorc, -1, 0, 0, &kept) && kept == 8);                // code 1 (FUN_005606b0): the javelins
        held = item("2ax"); held->id = 11;
        kept = 0;
        assert(!equip(cursor_tables, hands, held, 4, sorc, -1, 0, 0, &kept) && kept == 0);               // code 7 with no room: refused, nothing kept
    }
    {   // The wielded weapon (inventory +0x1c, weapon-switch.md): one goes in
        // (FUN_0063d1d0) when none is wielded; one comes off (FUN_0063d2b0)
        // and the other hand's usable item takes it.
        std::vector<Item> hands;
        bool first_wielded = false;
        held = item("jav"); held->quantity = 10;
        assert(equip(cursor_tables, hands, held, 5, barb) && wielded_weapon(cursor_tables, hands) == item_at(hands, 1, 5));   // the first one in
        held = item("ssd");
        assert(equip(cursor_tables, hands, held, 4, barb) && wielded_weapon(cursor_tables, hands) == item_at(hands, 1, 5));   // stays the left's
        // Throw (FUN_0056f460): the right's sword first (FUN_0063c9b0), not
        // the wielded one, so the other hand's javelins (FUN_00643d60).
        int thrown = throw_hand(cursor_tables, hands, &first_wielded);
        assert(thrown >= 0 && hands[std::size_t(thrown)].code == "jav" && !first_wielded);
        // The javelins swapped for a sword (code 5, FUN_00560f00): they come
        // off beside the right's sword, which is wielded from then on.
        held = item("ssd");
        assert(equip(cursor_tables, hands, held, 5, barb) && held && held->code == "jav" && !held->wielded);
        assert(wielded_weapon(cursor_tables, hands) == item_at(hands, 1, 4));
        thrown = throw_hand(cursor_tables, hands, &first_wielded);
        assert(thrown >= 0 && &hands[std::size_t(thrown)] == item_at(hands, 1, 4) && first_wielded);
        // The right's to the cursor (FUN_00560cd0): the left's sword takes it.
        std::optional<Item> cursor;
        const auto right = std::ranges::find_if(hands, [](const Item& worn) { return worn.slot == 4; });
        wield_leaves(cursor_tables, hands, *right);
        assert(pick_up(hands, cursor, std::size_t(right - hands.begin())) && !cursor->wielded);
        assert(wielded_weapon(cursor_tables, hands) == item_at(hands, 1, 5));
        // Broken (FUN_0055f850): off, and nothing beside to take it.
        wield_leaves(cursor_tables, hands, hands[0]);
        hands[0].flags |= 0x100u;
        assert(!wielded_weapon(cursor_tables, hands) && throw_hand(cursor_tables, hands) == -1);
        // Mended (FUN_0055f900): back in, wielded again.
        hands[0].flags &= ~0x100u;
        wield_enters(cursor_tables, hands, hands[0]);
        assert(wielded_weapon(cursor_tables, hands) == &hands[0]);
        // A loaded pair: the first weapon in the items' order.
        std::vector<Item> loaded = { item("ssd"), item("jav") };
        loaded[0].location = loaded[1].location = d2d::d2s::item_location::kEquipped;
        loaded[0].slot = 5; loaded[1].slot = 4;
        assert(wield_settle(cursor_tables, loaded) == 0);   // the javelin went in with the sword wielded (FUN_005606b0 -> FUN_006233a0)
        assert(wielded_weapon(cursor_tables, loaded) == &loaded[0] && !loaded[1].wielded);
        loaded[0].slot = 12;                                // the switch's (0xb / 0xc): not wielded, keeps nothing
        assert(wield_settle(cursor_tables, loaded) == -1 && wielded_weapon(cursor_tables, loaded) == &loaded[1]);
        loaded[0].slot = 5;
        std::swap(loaded[0], loaded[1]);                    // the javelin first: kept when the sword goes in
        assert(wield_settle(cursor_tables, loaded) == 0 && wielded_weapon(cursor_tables, loaded) == &loaded[0]);
        // A shield takes the mark from a sword coming off (FUN_0063d2b0: any
        // usable item), but isn't a wielded weapon (FUN_0063bef0: weap only).
        std::vector<Item> guard;
        held = item("ssd");
        assert(equip(cursor_tables, guard, held, 4, sorc));
        held = item("buc");
        assert(equip(cursor_tables, guard, held, 5, sorc) && wielded_weapon(cursor_tables, guard) == item_at(guard, 1, 4));
        wield_leaves(cursor_tables, guard, guard[0]);
        assert(guard[1].wielded && !wielded_weapon(cursor_tables, guard));
    }
    {   // FUN_0055dbc0: worn gear short of its requirements gets flag 0x4000
        // (its stats off, FUN_0063d2b0); flagged gear that meets them again
        // loses it (FUN_0063d1d0), repeated while one changed.
        auto worn = [](const char* code, int slot) { Item worn_item = item(code); worn_item.location = 1; worn_item.slot = slot; return worn_item; };
        auto plus_strength = [](Item&& gear_item) { gear_item.props.push_back({ .stat = d2d::d2s::kStr, .value = 10 }); return gear_item; };
        const auto strength_of = [](const std::vector<Item>& gear) {   // 20 own, plus the unflagged worn gear's
            Wearer self{ .cls = d2d::d2s::kSorceress, .str = 20, .dex = 30, .lvl = 10 };
            for (const auto& each : gear)
                if (each.location == 1 && item_usable(each))
                    for (const auto& prop : each.props) if (prop.stat == d2d::d2s::kStr) self.str += prop.value;
            return self;
        };
        const auto base_level = [](const Item&) { return -1; };
        const auto flagged = [](const Item& gear_item) { return (gear_item.flags & 0x4000u) != 0; };
        std::vector<Item> gear = { worn("ssd", 4), plus_strength(worn("cap", 1)) };
        const auto settle = [&](std::vector<Item>& worn_gear) { settle_requirements(cursor_tables, worn_gear, [&] { return strength_of(worn_gear); }, base_level); };
        wield_settle(cursor_tables, gear);
        settle(gear);
        assert(!flagged(gear[0]) && gear[0].wielded);                     // 30 strength: the sword's 25 met
        gear[1].location = 0;                                              // the cap off
        settle(gear);
        assert(flagged(gear[0]) && !wielded_weapon(cursor_tables, gear));   // 20: flagged, and no longer wielded
        gear[1].location = 1;                                              // back on
        settle(gear);
        assert(!flagged(gear[0]) && wielded_weapon(cursor_tables, gear) == &gear[0]);
        // Its own stats: unflagged, they count toward its own requirements;
        // flagged, they're off, so it stays flagged.
        std::vector<Item> own = { plus_strength(worn("ssd", 4)) };
        settle(own);
        assert(!flagged(own[0]));
        own[0].flags |= 0x4000u;
        settle(own);
        assert(flagged(own[0]));
        // Repeated: the left hand's shield (+10) is cleared after the right's
        // sword was passed over, and then the sword passes too.
        std::vector<Item> pair = { worn("ssd", 4), plus_strength(worn("buc", 5)) };
        pair[0].flags |= 0x4000u;
        pair[1].flags |= 0x4000u;
        settle(pair);
        assert(!flagged(pair[0]) && !flagged(pair[1]) && wielded_weapon(cursor_tables, pair) == &pair[0]);
        // FUN_0055db00: a quiver needs its bow in the other hand.
        std::vector<Item> quiver = { worn("aqv", 5) };
        settle(quiver);
        assert(flagged(quiver[0]));
        quiver.push_back(worn("sbw", 4));
        settle(quiver);
        assert(!flagged(quiver[0]));
        // A broken item is left alone; the weapon switch's slots aren't walked.
        std::vector<Item> spare = { worn("ssd", 4), worn("ssd", 11) };
        spare[0].flags |= 0x100u;
        settle(spare);
        assert(!flagged(spare[0]) && !flagged(spare[1]));
    }
    // FUN_0063dbc0: a quiver joins only the bow it's for (issue #139: arrows
    // beside a staff). Into the free hand it takes the other one's place.
    std::vector<Item> staff;
    held = item("sst");
    assert(equip(cursor_tables, staff, held, 4, sorc));
    held = item("aqv");
    assert(equip(cursor_tables, staff, held, 5, sorc) && held && held->code == "sst" && item_at(staff, 1, 5) && !item_at(staff, 1, 4));
    std::vector<Item> sword;
    held = item("ssd");
    assert(equip(cursor_tables, sword, held, 4, sorc));
    held = item("aqv");
    assert(equip(cursor_tables, sword, held, 5, sorc) && held && held->code == "ssd");  // not beside a one-hander either
    held = item("am1");
    assert(equip(cursor_tables, sword, held, 4, Wearer{ .cls = d2d::d2s::kAmazon, .str = 30, .dex = 30, .lvl = 10 }) && !held);   // an Amazon bow Shoots bowq

    // Belt: beltables only, swap in place.
    std::vector<Item> belt;
    held = item("cap");
    assert(!put_in_belt(cursor_tables, belt, held, 0, 4));
    held = item("hp1");
    assert(put_in_belt(cursor_tables, belt, held, 2, 4) && !held && belt[0].location == 2 && belt[0].column == 2);
    held = item("hp1");
    assert(put_in_belt(cursor_tables, belt, held, 2, 4) && held && belt.size() == 1);
    assert(!put_in_belt(cursor_tables, belt, held, 4, 4));                               // no such box

    // A smaller belt (FUN_005608c0): boxes 4.. go to the inventory, box order,
    // the rest returned to drop; boxes it has stay.
    std::vector<d2d::d2s::Item> spilling;
    for (const int box : { 9, 1, 4, 13 }) {
        spilling.push_back(item("hp1"));
        spilling.back().location = d2d::d2s::item_location::kBelt;
        spilling.back().column = box;
        spilling.back().id = box;
    }
    const auto spilt = spill_belt(cursor_tables, spilling, 4, 2, 1);                        // a 2 x 1 inventory
    assert(spilt.size() == 1 && spilt[0].id == 13);
    assert(std::ranges::count(spilling, d2d::d2s::item_location::kBelt, &d2d::d2s::Item::location) == 1);
    for (const int box : { 4, 9 }) {
        const auto moved = std::ranges::find(spilling, box, &d2d::d2s::Item::id);
        assert(moved != spilling.end() && moved->location == d2d::d2s::item_location::kStored && moved->panel == d2d::d2s::item_panel::kInventory);
    }
    assert(spill_belt(cursor_tables, spilling, 4, 2, 1).empty());                           // nothing past box 3 left

    // Stat points: vitality adds life and stamina, energy mana (quarters,
    // 8.8 fixed), never more than there are points.
    d2d::d2s::Stats spend_stats;
    spend_stats.values[d2d::d2s::kStatPts] = 5;
    spend_stats.values[d2d::d2s::kLife] = spend_stats.values[d2d::d2s::kMaxLife] = 50 << 8;
    const ClassGains amazon{ .life_per_vit = 12, .stamina_per_vit = 4, .mana_per_energy = 6 };
    assert(spend_stat_points(spend_stats, d2d::d2s::kVit, 2, amazon) == 2);
    assert(spend_stats.get(d2d::d2s::kVit) == 2 && spend_stats.fixed(d2d::d2s::kMaxLife) == 56 && spend_stats.fixed(d2d::d2s::kLife) == 56);
    assert(spend_stats.fixed(d2d::d2s::kMaxStamina) == 2);
    assert(spend_stat_points(spend_stats, d2d::d2s::kEne, 1, amazon) == 1 && spend_stats.get(d2d::d2s::kMaxMana) == 6 * 64);   // 1.5 mana
    assert(spend_stat_points(spend_stats, d2d::d2s::kStr, 10, amazon) == 2 && spend_stats.get(d2d::d2s::kStr) == 2);         // only 2 left
    assert(spend_stat_points(spend_stats, d2d::d2s::kDex, 1, amazon) == 0 && spend_stats.get(d2d::d2s::kStatPts) == 0);
    // Akara's reset undoes it all: the 5 points back, life / stamina /
    // mana to where they were, skills' points back.
    spend_stats.skills[3] = 4; spend_stats.skills[7] = 1;
    respec(spend_stats, { 0, 0, 0, 0 }, amazon);
    assert(spend_stats.get(d2d::d2s::kStatPts) == 5 && spend_stats.get(d2d::d2s::kStr) == 0 && spend_stats.get(d2d::d2s::kVit) == 0);
    assert(spend_stats.fixed(d2d::d2s::kMaxLife) == 50 && spend_stats.fixed(d2d::d2s::kLife) == 50 && spend_stats.get(d2d::d2s::kMaxMana) == 0);
    assert(spend_stats.get(d2d::d2s::kSkillPts) == 5 && spend_stats.skills[3] == 0);

    // Repair: missing / max of the base, rep mult; ethereal and whole items don't.
    Tables tables_copy = std::move(tables);
    tables_copy.npc_prices["Charsi"].rep = 512;
    tables_copy.item_info["hax"].type = "axe"; tables_copy.types["axe"].repair = true;     // ItemTypes Repair, a durability column
    tables_copy.types["helm"].repair = true;
    tables_copy.item_info["big"].type = "axe";
    tables_copy.item_base["hax"].durability = tables_copy.item_base["hlm"].durability = tables_copy.item_base["big"].durability = 40;
    Item worn = item("hax"); worn.max_durability = 40; worn.durability = 10;
    assert(repair_cost(tables_copy, worn, "Charsi", header) == 1000 * 30 / 40 / 2);
    Item worn_socketed = worn; worn_socketed.socketed_items = { item("gem") };
    assert(repair_cost(tables_copy, worn_socketed, "Charsi", header) == (1000 + 100) * 30 / 40 / 2);   // + half the gem's cost (FUN_006292f0)
    Item whole = worn; whole.durability = 40;
    Item ghost = worn; ghost.ethereal = true;
    assert(repair_cost(tables_copy, whole, "Charsi", header) == 1 && repair_cost(tables_copy, ghost, "Charsi", header) == 0);   // whole: the minimum (0062fd5c)
    Item unknown_worn = worn; unknown_worn.identified = false;
    assert(repair_cost(tables_copy, unknown_worn, "Charsi", header) == 0);            // unidentified: no repair
    Item tough = worn; tough.props = { { .stat = 73, .value = 10 } };        // +10 max: 50
    assert(max_durability(tough) == 50 && repair_cost(tables_copy, tough, "Charsi", header) == 1000 * 40 / 50 / 2);
    Item forever = worn; forever.props = { { .stat = 152, .value = 1 } };
    assert(repair_cost(tables_copy, forever, "Charsi", header) == 0);
    // A corpse's item to its slot or the other side (FUN_0055f2d0 / FUN_0055f240).
    assert(corpse_slot(4, false, true) == 4 && corpse_slot(4, true, false) == 5 && corpse_slot(4, true, true) == -1);
    assert(corpse_slot(6, true, false) == 7 && corpse_slot(12, true, false) == 11 && corpse_slot(1, false, false) == 1);
    assert(other_side(3) == 0 && corpse_slot(3, true, false) == 0);                      // no other side: nowhere
    // The corpse a save keeps (FUN_005697f0): the dearest repair, 1 + each item's (a whole one 1), a tie the later.
    {
        Item purse = item("gld");
        const std::vector<Item> dear{ worn }, cheap{ whole, purse }, none{}, cheap_too{ whole };
        assert(corpse_to_save(tables_copy, { &dear, &cheap }, "Charsi", header, 0) == 0);           // the older, dearer one
        assert(corpse_to_save(tables_copy, { &cheap, &cheap_too }, "Charsi", header, 0) == 1);      // 2 and 2 (gold free): the later
        assert(corpse_to_save(tables_copy, { &cheap_too, &none }, "Charsi", header, 0) == 0);       // an empty corpse never
        assert(corpse_to_save(tables_copy, { &none }, "Charsi", header, 0) == -1);
    }
    Item dented = item("hlm"); dented.defense = 15; dented.max_durability = 40; dented.durability = 10;
    assert(repair_cost(tables_copy, dented, "Charsi", header) == 750 * 30 / 40 / 2);   // the armor's scaled base
    // No repair without ItemTypes Repair or a durability (FUN_0062e660, FUN_00629930): a type without Repair,
    // a base with nodurability (vanilla bows, crossbows and throwing potions all have nodurability 1).
    // 2 cases (bow: no Repair; crossbow: nodurability); evidence: the repair-gate row of the game.exe oracle,
    // 7,908 gate cases over all 659 bases (0 differ on this change), and 3 more below with charges missing.
    tables_copy.types["bow"] = {}; tables_copy.types["xbow"].repair = true;
    tables_copy.item_info["sbw"] = { .type = "bow", .kind = 2 }; tables_copy.item_info["lxb"] = { .type = "xbow", .kind = 2 };
    tables_copy.item_base["sbw"] = tables_copy.item_base["hax"]; tables_copy.item_base["lxb"] = tables_copy.item_base["hax"];
    tables_copy.item_base["lxb"].no_durability = true;
    Item worn_bow = worn; worn_bow.code = "sbw";
    Item worn_crossbow = worn; worn_crossbow.code = "lxb";
    assert(repair_cost(tables_copy, worn_bow, "Charsi", header) == 0 && repair_cost(tables_copy, worn_crossbow, "Charsi", header) == 0);
    Store smith; smith.npc_id = "Charsi";
    d2d::d2s::Stats wallet; wallet.values[kGold] = 100; wallet.values[kGoldBank] = 300;
    assert(store_repair(tables_copy, smith, worn, wallet) && worn.durability == 40 && wallet.get(kGold) == 0 && wallet.get(kGoldBank) == 25);
    worn.durability = 0;
    assert(!store_repair(tables_copy, smith, worn, wallet) && worn.durability == 0);   // 500 > 25: can't pay
    // Missing charges (FUN_00628d30, called with 10000): missing / max of
    // cost mult x (level + 2 + reqlevel / 6 x 2) x 10000 / 1024 + cost add,
    // after the rep mult; none on an ethereal item. Skill 54 at level 3,
    // reqlevel 18: 110000 / 1024 = 107, x 256 + 100 = 27492; 5 of 10 gone.
    tables_copy.skill_costs.assign(55, { 0, 0 }); tables_copy.skill_costs[54] = { 256, 100 };
    tables_copy.skill_levels.assign(55, { 0, 0 }); tables_copy.skill_levels[54] = { 18, 20 };
    const std::vector<d2d::d2s::ItemProp> half_charged{ { .stat = 204, .param = 54 << 6 | 3, .value = 10 << 8 | 5 } };
    Item wand = std::move(whole); wand.props = half_charged;
    assert(charges_repair_cost(tables_copy, wand) == 5 * 27492 / 10 && repair_cost(tables_copy, wand, "Charsi", header) == 5 * 27492 / 10);
    Item worn_wand = std::move(worn); worn_wand.durability = 10; worn_wand.props = half_charged;
    assert(repair_cost(tables_copy, worn_wand, "Charsi", header) == 1000 * 30 / 40 / 2 + 5 * 27492 / 10);
    // A bow (no Repair; durable, 10 of 40) and a crossbow (nodurability) with charges missing pass the gate on them
    // and keep their base (0062f9e7): the bow its missing share, the crossbow all of it. Evidence: the base-part row
    // of the game.exe oracle (FUN_0062efb0 mode 3, 0062f9b6..0062fa90).
    Item charged_bow = worn_bow; charged_bow.props = half_charged;
    Item charged_crossbow = worn_crossbow; charged_crossbow.props = half_charged;
    assert(repair_cost(tables_copy, charged_bow, "Charsi", header) == 1000 * 30 / 40 / 2 + 5 * 27492 / 10);
    assert(repair_cost(tables_copy, charged_crossbow, "Charsi", header) == 1000 / 2 + 5 * 27492 / 10);
    charged_bow.durability = 40;
    assert(repair_cost(tables_copy, charged_bow, "Charsi", header) == 5 * 27492 / 10);   // whole: the charges only
    Item ghost_wand = wand; ghost_wand.ethereal = true;
    assert(repair_cost(tables_copy, ghost_wand, "Charsi", header) == 0);
    // The repair refills them (FUN_0055fe80): left back to max.
    wallet.values[kGold] = 20000;
    assert(store_repair(tables_copy, smith, wand, wallet) && wand.props[0].value == (10 << 8 | 10) && wallet.get(kGold) == 20000 - 5 * 27492 / 10);
    assert(repair_cost(tables_copy, wand, "Charsi", header) == 1 && !needs_repair(tables_copy, wand) && !recharge(wand));

    // Healing raises life/mana to max, never lowers gear-boosted values.
    d2d::d2s::Stats hurt;
    hurt.values[d2d::d2s::kLife] = 10 << 8; hurt.values[d2d::d2s::kMaxLife] = 50 << 8;
    hurt.values[d2d::d2s::kMana] = 90 << 8; hurt.values[d2d::d2s::kMaxMana] = 60 << 8;
    heal(hurt);
    assert(hurt.fixed(d2d::d2s::kLife) == 50 && hurt.fixed(d2d::d2s::kMana) == 90);
    assert(is_healer(148) && is_healer(176) && !is_healer(154));          // Akara and Atma yes, Charsi no

    // Skills: character level, prerequisites, max level, points.
    constexpr std::array<int, 4> kNoReq{};
    Tables skill_tables;
    skill_tables.class_skills[0] = { { .name = "a", .req_level = 1 }, { .name = "b", .req_level = 6, .req = { 0, -1, -1 } },
                          { .name = "c", .req_level = 1, .max_level = 1 } };
    std::array<std::uint8_t, 30> levels{};
    d2d::d2s::Stats skill_stats;
    skill_stats.values[d2d::d2s::kLevel] = 6;
    skill_stats.values[d2d::d2s::kSkillPts] = 3;
    assert(!can_learn(skill_tables, 0, 1, levels, 6, kNoReq));                                     // needs skill 0 first
    assert(learn_skill(skill_tables, 0, 0, levels, skill_stats, kNoReq) && levels[0] == 1 && skill_stats.get(d2d::d2s::kSkillPts) == 2);
    assert(!can_learn(skill_tables, 0, 1, levels, 5, kNoReq) && can_learn(skill_tables, 0, 1, levels, 6, kNoReq));       // level 6 needed
    assert(learn_skill(skill_tables, 0, 2, levels, skill_stats, kNoReq) && !learn_skill(skill_tables, 0, 2, levels, skill_stats, kNoReq));  // max level 1
    assert(learn_skill(skill_tables, 0, 1, levels, skill_stats, kNoReq) && skill_stats.get(d2d::d2s::kSkillPts) == 0);
    assert(!learn_skill(skill_tables, 0, 0, levels, skill_stats, kNoReq));                                  // out of points
    assert(!can_learn(skill_tables, 7, 0, levels, 99, kNoReq) && !can_learn(skill_tables, 0, 29, levels, 99, kNoReq));   // no such class / skill
    // FUN_00644920: a row without InGame never; strength, energy, dexterity, vitality (stats 0..3, whole) at
    // reqstr / reqint / reqdex / reqvit.
    skill_tables.class_skills[1] = { { .name = "d", .in_game = false }, { .name = "e", .req_stat = { 30, 20, 25, 40 } } };
    std::array<std::uint8_t, 30> fresh{};
    assert(!can_learn(skill_tables, 1, 0, fresh, 99, kNoReq));
    assert(can_learn(skill_tables, 1, 1, fresh, 1, { 30, 20, 25, 40 }));
    for (std::size_t stat = 0; stat < 4; ++stat) {
        std::array<int, 4> short_one{ 30, 20, 25, 40 };
        --short_one[stat];
        assert(!can_learn(skill_tables, 1, 1, fresh, 1, short_one));
    }

    // Item generation.
    Tables gamble_tables = std::move(cursor_tables);                                                          // the cursor tables' types
    gamble_tables.item_base["cap"] = { .minac = 3, .maxac = 5, .cost = 100, .level = 1, .durability = 12, .gamble_cost = 3016,
                           .normcode = "cap", .ubercode = "xap", .ultracode = "uap" };
    gamble_tables.item_base["xap"] = { .cost = 500, .level = 22 };
    gamble_tables.item_info["xap"] = { .width = 2, .height = 2, .type = "helm", .kind = 1 };   // the exceptional cap takes the helm affixes too
    gamble_tables.item_base["uap"] = { .cost = 900, .level = 52 };
    gamble_tables.item_base["rin"] = { .gamble_cost = 50000 };
    gamble_tables.properties["str"] = { { .func = 1, .stat = 0 } };
    gamble_tables.properties["res-all"] = { { .func = 1, .stat = 39 }, { .func = 3, .stat = 43 } };
    gamble_tables.properties["skilltab"] = { { .func = 10, .stat = 188 } };
    gamble_tables.properties["hit-skill"] = { { .func = 11, .stat = 198 } };
    gamble_tables.properties["dmg%"] = { { .func = 7 } };
    gamble_tables.skill_id["Frost Nova"] = 44;
    gamble_tables.prefixes = { {}, { .name = "Hard", .level = 1, .group = 1, .frequency = 1, .spawnable = true, .rare = true,
                         .itypes = { "helm" }, .mods = { { "str", "", 5, 5 } } },
                   { .name = "Hard2", .level = 1, .group = 1, .frequency = 1, .spawnable = true, .rare = true,
                     .itypes = { "helm" }, .mods = { { "str", "", 7, 7 } } },
                   { .name = "Late", .level = 50, .group = 2, .frequency = 1, .spawnable = true, .itypes = { "helm" } } };
    gamble_tables.suffixes = { {}, { .name = "of Res", .level = 1, .group = 3, .frequency = 1, .spawnable = true, .rare = true,
                         .itypes = { "helm" }, .mods = { { "res-all", "", 10, 10 } } } };
    gamble_tables.uniques = { { .code = "cap", .level = 1, .mods = { { "skilltab", "4", 2, 2 }, { "hit-skill", "Frost Nova", 10, 3 } } } };
    gamble_tables.rare_prefixes = 10; gamble_tables.rare_suffixes = 10;
    gamble_tables.rare_prefix_names = { { .itypes = { "helm" } } };   // a rare's names (FUN_005c1ab0)
    gamble_tables.rare_suffix_names = { { .itypes = { "helm" } } };
    Rng roll{ 7 };

    assert(affix_level(10, 1, 0) == 10 && affix_level(99, 60, 0) == 99 && affix_level(80, 60, 0) == 61);
    assert(affix_level(30, 20, 1) == 31 && affix_level(98, 20, 3) == 99);   // magic lvl: added, clamped
    // Groups: after one group-1 prefix no other group-1 one fits; level 50 is too high.
    assert(pick_affix(gamble_tables, gamble_tables.prefixes, "helm", 10, false, { 1 }, roll) == 0);
    for (int i = 0; i < 20; ++i) {
        const auto magic_cap = generate_item(gamble_tables, "cap", 10, 4, roll);
        assert(magic_cap.quality == 4 && magic_cap.identified && magic_cap.defense >= 3 && magic_cap.defense <= 5 && magic_cap.durability == 12);
        assert((magic_cap.prefix == 0 || magic_cap.prefix == 1 || magic_cap.prefix == 2) && (magic_cap.suffix == 0 || magic_cap.suffix == 1));
        assert(magic_cap.prefix || magic_cap.suffix);
    }
    // No affix fits: never a magic item without one; it goes superior (FUN_00557320).
    Tables bare_tables = gamble_tables;
    bare_tables.prefixes = { {} }; bare_tables.suffixes = { {} };
    assert(generate_item(bare_tables, "cap", 10, 4, roll).quality == 3);
    const auto rare = generate_item(gamble_tables, "cap", 10, 6, roll);
    int pre = 0, suf = 0;
    for (int j = 0; j < 6; ++j) (j % 2 ? suf : pre) += rare.affixes[std::size_t(j)] != 0;
    assert(rare.quality == 6 && pre == 1 && suf == 1 && rare.rare1 == 2 && rare.rare2 == 1);   // one per group
    const auto uni = generate_item(gamble_tables, "cap", 10, 7, roll);
    assert(uni.quality == 7 && uni.unique_id == 0 && uni.props.size() == 2);
    assert(uni.props[0].stat == 188 && uni.props[0].param == (1 << 3 | 1) && uni.props[0].value == 2);   // sorc tab 1
    assert(uni.props[1].stat == 198 && uni.props[1].param == (3 | 44 << 6) && uni.props[1].value == 10);
    assert(generate_item(gamble_tables, "cap", 10, 5, roll).quality == 4);              // no set cap: remade magic (FUN_00557380)
    {   // A forced row (struct +0x40, row + 1) that fits wins with no draw (FUN_005566b0); one that doesn't fit rolls.
        Tables two = gamble_tables;
        two.uniques.push_back({ .code = "cap", .level = 1, .rarity = 1000 });
        two.uniques.push_back({ .code = "rin", .level = 1 });
        Rng forced{ 9 }, still{ 9 };
        const auto made = generate_item(two, "cap", 10, 7, forced, nullptr, nullptr, false, 0, 1);
        const auto same = generate_item(two, "cap", 10, 7, still, nullptr, nullptr, false, 0, 1);
        assert(made.unique_id == 0 && same.unique_id == 0 && forced.low == still.low);
        Rng plain{ 9 }, picked{ 9 };
        const auto unforced = generate_item(two, "cap", 10, 7, plain);
        const auto off_code = generate_item(two, "cap", 10, 7, picked, nullptr, nullptr, false, 0, 3);   // row 2 is a ring's: no fit
        assert(unforced.unique_id == off_code.unique_id && plain.low == picked.low);
        Rng drawn{ 9 }, skipped{ 9 };
        (void)generate_item(gamble_tables, "cap", 10, 7, drawn);              // its one cap row, rand(1) drawn
        (void)skipped.next();
        (void)generate_item(two, "cap", 10, 7, skipped, nullptr, nullptr, false, 0, 1);
        assert(drawn.low == skipped.low);                                     // the same mods after one step less
    }
    const auto rare_cap = generate_item(gamble_tables, "cap", 10, 6, roll);
    for (const auto& prop : rare_cap.props) if (prop.stat == 43) assert(prop.value == 10); // res-all: func 3 repeats the value
    {   // apply_mod: min == max draws nothing; charges (FUN_0065f6a0) at a level off ilvl and reqlevel
        gamble_tables.properties["charged"] = { { .func = 19, .stat = 204 } };
        gamble_tables.skill_levels.assign(45, { 1, 20 });
        gamble_tables.skill_levels[44] = { 6, 20 };
        std::vector<d2d::d2s::ItemProp> got;
        Rng still{ 9 };
        apply_mod(gamble_tables, { "str", "", 5, 5 }, got, still);
        assert(got.size() == 1 && got[0].value == 5 && still.low == 9 && still.high == 666);
        got.clear();
        apply_mod(gamble_tables, { "charged", "Frost Nova", -20, 0 }, got, still);   // no item: ilvl 1, level 1, full
        assert(got.size() == 1 && got[0].param == (44 << 6 | 1) && got[0].value == 22 + 22 * 256 && still.low == 9);
        got.clear();
        d2d::d2s::Item item30;
        item30.ilvl = 30;
        const ModItem cap_item{ &item30, &gamble_tables.item_base["cap"], 1, false, false };
        apply_mod(gamble_tables, { "charged", "Frost Nova", -20, 0 }, got, still, &cap_item);   // level (30 - 6) / 4 + 1 = 7
        const int charges = 20 + 20 * 7 / 8;
        assert(got.size() == 1 && got[0].param == (44 << 6 | 7) && got[0].value >> 8 == charges);
        assert((got[0].value & 0xff) > charges / 8 && (got[0].value & 0xff) <= charges);
    }

    // Gambling: rings cost their gamble cost; upgrade odds grow with level.
    assert(gamble_price(gamble_tables, "rin", 50) == 50000);
    assert(gamble_upgrade(gamble_tables, "cap", 10) == std::pair(0, 0));
    assert(gamble_upgrade(gamble_tables, "cap", 30) == std::pair(401, 0));             // (30-22)*100/2+1
    assert(gamble_price(gamble_tables, "cap", 1) == ((0 - 0 + 5) * 250 / 3 + 100) * (11 / 3 + 20) / 15);
    {   // game.exe's qsort isn't stable: under 9 a selection sort swaps the first largest to the end.
        std::vector<std::pair<int, char>> keyed{ { 1, 'a' }, { 1, 'b' }, { 0, 'c' } };
        msvc_qsort(keyed, [](const auto& left, const auto& right) { return left.first < right.first; });
        assert(keyed[0].second == 'c' && keyed[1].second == 'b' && keyed[2].second == 'a');
    }
    // The upgrade (FUN_005786a0): (level - the upgrade's level) x GambleUber + 1 of 10000.
    GambleRates rates{ .uber = 1000, .ultra = 0 };
    Rng upgrade_seed{ 3 };
    assert(gamble_upgrade_code(gamble_tables, "cap", 22 + 10, rates, upgrade_seed) == "xap");   // 10001 of 10000: always
    const auto before = upgrade_seed.low;
    assert(gamble_upgrade_code(gamble_tables, "cap", 5, rates, upgrade_seed) == "cap" && upgrade_seed.low == before);   // (5 - 22) x 1000 + 1 under 1: no roll

    // The stock (FUN_00578790): 14 items, a ring and an amulet first, unidentified.
    gamble_tables.gamble = { "cap", "rin" };
    gamble_tables.item_base["rin"].level = 1;
    gamble_tables.item_info["rin"] = { .width = 1, .height = 1, .type = "ring" };
    gamble_tables.item_base["amu"] = { .level = 1, .gamble_cost = 60000 };
    gamble_tables.item_info["amu"] = { .width = 1, .height = 1, .type = "amul" };
    gamble_tables.types["ring"].store_page = 3;
    gamble_tables.types["amul"].store_page = 3;
    gamble_tables.types["helm"].store_page = 0;
    Rng proxy{ 11 }, game_seed{ 12 };
    Store gam = open_gamble(gamble_tables, "Gheed", d2d::rules::monster_ids::kGheed, 10, 0, true, proxy, game_seed);
    assert(gam.gamble && gam.tabs[0].size() + gam.tabs[3].size() == 14);
    assert(gam.tabs[3][0].code == "rin" && gam.tabs[3][1].code == "amu" && !gam.tabs[3][0].identified);
    for (const auto& stock : gam.tabs[0]) assert(stock.code == "cap" && stock.quality >= 4 && stock.quality <= 7 && stock.ilvl >= 5 && stock.ilvl <= 14);
    std::vector<Item> bag;
    d2d::d2s::Stats purse;
    purse.values[kLevel] = 10; purse.values[kGold] = 100; purse.values[kGoldBank] = 100000;
    gam.tab = 3;
    const auto rings = gam.tabs[3].size();
    assert(store_gamble(gamble_tables, gam, 0, bag, purse) == Trade::done && bag.size() == 1 && bag[0].code == "rin" && bag[0].identified);
    assert(purse.get(kGold) == 0 && purse.get(kGoldBank) == 100000 - 49900 && gam.tabs[3].size() == rings - 1);   // the bought one leaves
    assert(store_gamble(gamble_tables, gam, 0, bag, purse) == Trade::no_gold && bag.size() == 1);                                // the amulet: 60000, can't
    // Mercenaries: the hire list's offers and hiring.
    Tables merc_tables;
    merc_tables.hirelings = { { .version = 100, .id = 0, .act = 1, .difficulty = 1, .level = 3, .gold = 100, .exp_per_level = 100,
                      .hit_points = 45, .hp_per_level = 9, .def = 15, .def_per_level = 8, .str = 35, .str_per_level = 10,
                      .dex = 45, .dex_per_level = 16, .dmg_min = 1, .dmg_max = 3, .dmg_per_level = 5, .names = 41 },
                    { .version = 100, .id = 0, .act = 1, .difficulty = 1, .level = 36, .gold = 100 },   // other Level: skipped
                    { .version = 0, .id = 0, .act = 1, .difficulty = 1, .level = 3, .gold = 7 } };     // classic row
    for (int i = 0; i < 20; ++i) {
        const auto offer = merc_offer(merc_tables, true, 0, 0, 20, HireEntry{ i, roll.next() });
        assert(offer && offer->id == 0 && offer->level >= 15 && offer->level <= 19 && offer->name == i);
        const int level_delta = offer->level - 3;
        assert(offer->life == 45 + 9 * level_delta && offer->cost == 100 * (level_delta * 15 + 100) / 100 && offer->def == 15 + 8 * level_delta);
        assert(offer->str == 35 + (10 * level_delta >> 3) && offer->exp == std::uint32_t((offer->level + 1) * 100 * offer->level * offer->level));
    }
    assert(merc_offer(merc_tables, true, 0, 0, 1, HireEntry{ 0, 7 })->level == 2);     // never below 2
    assert(!merc_offer(merc_tables, true, 1, 0, 20, HireEntry{ 0, 7 }));              // no act 2 rows
    // FUN_00576070: 41 names, ten offered, each once; one hired leaves nine for hire.
    auto entries = hire_entries(41, roll);
    assert(entries.size() == 41 && std::ranges::count_if(entries, for_hire) == 10);
    std::ranges::find_if(entries, for_hire)->hired = true;
    assert(std::ranges::count_if(entries, for_hire) == 9);
    d2d::d2s::Header merc_header;
    d2d::d2s::Stats wallet2;
    wallet2.values[kGold] = 50; wallet2.values[kGoldBank] = 100;
    const MercOffer offer{ .id = 7, .level = 20, .cost = 120, .exp = 999, .seed = 5, .name = 3 };
    assert(hire(offer, merc_header, wallet2) && merc_header.merc_type == 7 && merc_header.merc_seed == 5 && merc_header.merc_name == 3 && merc_header.merc_exp == 999);
    assert(wallet2.get(kGold) == 0 && wallet2.get(kGoldBank) == 30 && !hire(offer, merc_header, wallet2));
    // Resurrection: level^2 / 2 * 15 (integer halving), capped at 50,000.
    assert(merc_resurrect_cost(1) == 0 && merc_resurrect_cost(5) == 180 && merc_resurrect_cost(20) == 3000 && merc_resurrect_cost(98) == 50000);
    // The merc's kill share (FUN_0057e860): 86 / 256 of the award unless its own blow, then twice;
    // none at or over its owner's level or at 98.
    assert(merc_kill_exp(1000, 300, false, 10, 20) == 1000 + 300 * 86 / 256 * 2 && merc_kill_exp(1000, 300, true, 10, 20) == 1600);
    assert(merc_kill_exp(1000, 300, true, 20, 20) == 1000 && merc_kill_exp(1000, 300, true, 98, 99) == 1000 && merc_kill_exp(1000, 2, false, 10, 20) == 1000);
    assert(resurrect_merc(5, merc_header, wallet2) == Trade::refused);                // alive
    merc_header.merc_dead = true;
    wallet2.values[kGold] = 100; wallet2.values[kGoldBank] = 100;
    assert(resurrect_merc(5, merc_header, wallet2) == Trade::hireling && !merc_header.merc_dead && wallet2.get(kGold) == 0 && wallet2.get(kGoldBank) == 20);
    merc_header.merc_dead = true;
    assert(resurrect_merc(5, merc_header, wallet2) == Trade::no_gold && merc_header.merc_dead);   // 20 < 180

    // Identify (FUN_0062a530): inventory, cube and worn items; not the stash or the belt.
    std::vector<Item> unid = { stored("cap", 1, 0, 0), stored("cap", 5, 0, 0), item("cap"), stored("cap", 4, 0, 0), item("hp1") };
    unid[2].location = 1;
    unid[4].location = 2;
    for (auto& unknown : unid) unknown.identified = false;
    assert(unidentified(unid) == 3 && identify_all(unid) == 3 && unidentified(unid) == 0 && !unid[1].identified && !unid[4].identified);

    // D2's seed: low * 0x6AC690C5 + high, high starting at 666.
    Rng rng2{ 1 };
    assert(rng2.next() == 0x6AC6935Fu && rng2.high == 0);
    Rng rng_a{ 5 }, rng_b{ 5 };
    assert(rng_a(8) == int(rng_b.next() & 7));                                    // power of two: mask
    Rng rng_c{ 5 }, rng_d{ 5 };
    assert(rng_c(10) == int(rng_d.next() % 10) && Rng{}(0) == 0);                 // else modulo; < 1 -> 0

    // Belt potions: the bottom one goes, the column drops a row.
    Tables potion_tables;
    potion_tables.potions["hp1"] = { .life = 30, .ticks = 192 };
    auto in_belt = [](const char* code, int box) { d2d::d2s::Item belt_item; belt_item.code = code; belt_item.location = 2; belt_item.column = box; return belt_item; };
    std::vector<d2d::d2s::Item> belt_items{ in_belt("hp1", 1), in_belt("hp1", 5), in_belt("isc", 2) };
    assert(drink_belt(potion_tables, belt_items, 1) == "hp1" && belt_items.size() == 2 && belt_items[0].column == 1);
    assert(drink_belt(potion_tables, belt_items, 2).empty() && drink_belt(potion_tables, belt_items, 0).empty() && belt_items.size() == 2);   // a scroll, nothing

    // A potion's amount: calc << 8, the class's bonus, no roll at 0 vitality.
    Rng potion_rng{ 9 };
    assert(potion_amount(30, 0, true, 0, potion_rng) == 11520 && potion_amount(30, 4, true, 0, potion_rng) == 15360);   // Amazon x1.5, Barbarian x2
    assert(potion_amount(30, 1, true, 0, potion_rng) == 7680 && potion_amount(20, 1, false, 0, potion_rng) == 10240);   // Sorceress: life x1, mana x2
    assert(potion_amount(20, 4, false, 0, potion_rng) == 5120 && potion_amount(20, 6, false, 0, potion_rng) == 7680);
    assert(potion_amount(30, -1, true, 0, potion_rng) == 15360 && potion_amount(20, -1, false, 0, potion_rng) == 5120);   // a hireling: life x2, mana x1
    Rng roll_a{ 9 }, roll_b{ 9 };
    const int half = roll_b(50) >> 1;
    assert(potion_amount(30, 1, true, 50, roll_a) == (roll_b(100) < half ? 15360 : 7680));                        // rand(vit) / 2 > rand(100): doubled
    // The state over what's left: hp1 alone 7680 / 192 a frame; another
    // with 96 frames left: (40 x 96 + 7680) / (96 + 192).
    assert(potion_rate(0, 0, 7680, 192) == 40 && potion_rate(40, 96, 7680, 192) == 40 && potion_rate(40, 96, 15360, 160) == 75);
    // Mana a frame (FUN_005806f0): 20 mana over 120 s is 5120 / 3000, a
    // whole 1 (not 1.7); +50 % of 1 truncates to 1; 200 mana 17, +50 % 25.
    assert(mana_per_frame(20 << 8, 120, 0, 0) == 1 && mana_per_frame(20 << 8, 120, 50, 0) == 1);
    assert(mana_per_frame(200 << 8, 120, 0, 0) == 17 && mana_per_frame(200 << 8, 120, 50, 0) == 25 && mana_per_frame(200 << 8, 0, 0, 3) == 9);
    // Find Potion (FUN_005d8100): Act 1 Normal hp2 / mp2 (roll < 30) / rvs
    // (30..39); the Cold Plains still act 1; Lut Gholein (40) act 2; Hell's last row.
    assert(find_potion(2, 0, 50, 30, 10) == "hp2" && find_potion(2, 0, 29, 30, 10) == "mp2" && find_potion(3, 0, 35, 30, 10) == "rvs");
    assert(find_potion(40, 0, 50, 30, 10) == "hp3" && find_potion(109, 2, 0, 30, 10) == "mp5" && find_potion(1, 1, 99, 30, 10) == "hp4");

    // Picking up: hp potions to their column, then a free one (autobelt);
    // scrolls to their tome, else the inventory; keys onto their stack.
    Tables pick_tables;
    pick_tables.types["hpot"].beltable = pick_tables.types["mpot"].beltable = pick_tables.types["scro"].beltable = true;
    pick_tables.types["key"].autostack = true;
    for (const char* code : { "hp1", "hp2", "mp1" }) { pick_tables.item_base[code].autobelt = true; pick_tables.item_info[code].type = code[0] == 'h' ? "hpot" : "mpot"; }
    pick_tables.item_info["isc"].type = pick_tables.item_info["tsc"].type = "scro"; pick_tables.item_info["ibk"].type = "book"; pick_tables.item_base["ibk"].max_stack = 20;
    pick_tables.item_info["key"].type = "key"; pick_tables.item_base["key"].stackable = true; pick_tables.item_base["key"].max_stack = 12;
    auto ground_item = [](const char* code, int quantity) { d2d::d2s::Item picked; picked.code = code; picked.quantity = quantity; picked.location = 3; return picked; };
    std::vector<d2d::d2s::Item> carried{ in_belt("hp1", 2), in_belt("mp1", 0) };
    auto picked = ground_item("hp2", -1);
    assert(pick_up(pick_tables, carried, picked, 10, 4, 8) == Pickup::kGone && carried.back().location == 2 && carried.back().column == 6);   // hp1's column, a row up
    picked = ground_item("hp2", -1);
    assert(pick_up(pick_tables, carried, picked, 10, 4, 4) == Pickup::kGone && carried.back().column == 1);   // one row: hp's full, the first free column
    picked = ground_item("isc", -1);
    assert(pick_up(pick_tables, carried, picked, 10, 4, 4) == Pickup::kGone && carried.back().location == 0 && carried.back().panel == 1   // no tome: not the belt
           && carried.back().column == 9 && carried.back().row == 3);                                                                     // a player's 1-high best fit (free_spot)
    std::vector<d2d::d2s::Item> scroll_belt{ in_belt("tsc", 0), in_belt("isc", 3) };
    picked = ground_item("isc", -1);
    assert(pick_up(pick_tables, scroll_belt, picked, 10, 4, 8) == Pickup::kGone && scroll_belt.back().location == 2 && scroll_belt.back().column == 7);   // no tome: the scroll's column, a row up
    std::vector<d2d::d2s::Item> other_scroll_belt{ in_belt("tsc", 0) };
    picked = ground_item("isc", -1);
    assert(pick_up(pick_tables, other_scroll_belt, picked, 10, 4, 4) == Pickup::kGone
           && other_scroll_belt.back().location == 0 && other_scroll_belt.back().panel == 1);   // only a tsc column: the isc falls back to the inventory
    carried.push_back(stored("ibk", 1, 2, 0)); carried.back().quantity = 19;
    picked = ground_item("isc", -1);
    assert(pick_up(pick_tables, carried, picked, 10, 4, 4) == Pickup::kGone && carried.back().quantity == 20);
    carried.back().quantity = 15;
    picked = ground_item("ibk", 9);
    assert(pick_up(pick_tables, carried, picked, 10, 4, 4) == Pickup::kStays && carried.back().quantity == 20 && picked.quantity == 4);   // the rest stays on the ground
    {   // The tome by its Books row (FUN_0063c3b0: FUN_00627f80 slot 0, Item::tome), not its code: a
        // loaded tbk holding the isc's row takes it, an ibk holding another row doesn't.
        pick_tables.item_info["tbk"].type = "book"; pick_tables.item_base["tbk"].max_stack = 20;   // no later case reads tbk
        std::vector<d2d::d2s::Item> by_row{ stored("ibk", 1, 0, 0), stored("tbk", 1, 1, 0) };
        by_row[0].tome = 5; by_row[0].quantity = 3;
        by_row[1].tome = 1; by_row[1].quantity = 3;
        picked = ground_item("isc", -1); picked.tome = 1;
        const Pickup into_tbk = pick_up(pick_tables, by_row, picked, 10, 4, 4);
        assert(into_tbk == Pickup::kGone && by_row[0].quantity == 3 && by_row[1].quantity == 4 && by_row.size() == 2);
        picked = ground_item("ibk", 2); picked.tome = 5;
        const Pickup into_ibk = pick_up(pick_tables, by_row, picked, 10, 4, 4);
        assert(into_ibk == Pickup::kGone && by_row[0].quantity == 5 && by_row[1].quantity == 4);
        picked = ground_item("isc", -1); picked.tome = 7;   // no tome of its row: the inventory
        const Pickup unmatched = pick_up(pick_tables, by_row, picked, 10, 4, 4);
        assert(unmatched == Pickup::kGone && by_row.size() == 3 && by_row.back().code == "isc"
               && by_row.back().location == d2d::d2s::item_location::kStored && by_row.back().panel == d2d::d2s::item_panel::kInventory);
    }
    carried.push_back(stored("key", 1, 4, 0)); carried.back().quantity = 10;
    picked = ground_item("key", 5);
    assert(pick_up(pick_tables, carried, picked, 10, 4, 4) == Pickup::kGone && carried[carried.size() - 2].quantity == 12 && carried.back().quantity == 3);
    picked = ground_item("key", 10);
    carried.push_back(stored("hp1", 1, 0, 0));                               // the 1 x 1 grid's one cell taken
    assert(pick_up(pick_tables, carried, picked, 1, 1, 4) == Pickup::kNoRoom && carried[carried.size() - 2].quantity == 12 && picked.quantity == 1);   // the stack fills, the rest has no room
    // Shift-click to the belt (FUN_0054d520): the pickup's box; a scroll
    // onto its own column (no tome step); the stash refused; no box: it stays.
    std::vector<d2d::d2s::Item> clicked{ in_belt("hp1", 0), in_belt("isc", 1), stored("hp2", 1, 0, 0), stored("isc", 1, 1, 0), stored("mp1", 5, 0, 0),
                                         stored("mp1", 1, 2, 0), stored("hp2", 1, 3, 0), stored("hp2", 1, 4, 0) };
    for (std::size_t i = 0; i < clicked.size(); ++i) clicked[i].id = int(i) + 1;
    assert(auto_belt(pick_tables, clicked, 3, 8) && clicked[2].location == 2 && clicked[2].column == 4);   // hp1's column, a row up
    assert(auto_belt(pick_tables, clicked, 4, 8) && clicked[3].column == 5);                               // the isc column
    assert(!auto_belt(pick_tables, clicked, 5, 8) && clicked[4].panel == 5);                               // in the stash
    assert(auto_belt(pick_tables, clicked, 6, 4) && clicked[5].column == 2);                               // one row: the first empty column
    assert(auto_belt(pick_tables, clicked, 7, 4) && clicked[6].column == 3);
    assert(!auto_belt(pick_tables, clicked, 8, 4) && clicked[7].location == 0 && clicked[7].panel == 1);   // no box: stays in the pack

    std::puts("test_rules: ok");
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_rules: %s\n", error.what());
    return 1;
}
