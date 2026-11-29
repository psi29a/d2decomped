// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: d2s mpq compcode
// FUN_0062cbe0 reads an item's defence, max durability, durability and
// socket count with ItemStatCost rows 31, 73, 72 and 194's Save Bits
// (less Save Add; durability 8 bits below version 0x60, the socket count
// no add), not fixed counts. Rows wider than 1.14d's move every field
// after them: the writer takes the same widths, so an armour crosses the
// View codec and a save whole.
// Synthetic tables: no game data.
#include <d2s_items.hpp>
#include <d2s_write.hpp>

#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>

using namespace d2d::d2s;

namespace {

Item armour() {
    Item item;
    item.code = "qui";
    item.identified = true;
    item.socketed = true;
    item.sockets = 3;
    item.ilvl = 1;
    item.location = item_location::kStored;
    item.panel = item_panel::kInventory;
    return item;
}

Item round_trip(const Item& item, const ItemTables& tables, std::uint32_t file_version) {
    detail::BitWriter writer;
    detail::write_item(writer, item, tables, file_version);
    detail::Bits bits{ writer.out, 0, file_version };
    return detail::item(bits, tables);
}

}  // namespace

int main() try {
    ItemTables vanilla;
    vanilla.armor = { "qui" };
    vanilla.stats.resize(195);
    vanilla.stats[kArmorClass] = { 11, 10, 0, 0, 10, 10 };       // 1.14d's rows
    vanilla.stats[kDurability] = { 9, 0, 0, 0, 8, 0 };
    vanilla.stats[kMaxDurability] = { 8, 0, 0, 0, 8, 0 };
    vanilla.stats[detail::kNumSocketsRow] = { 4, 0, 0, 0, 4, 0 };
    ItemTables wide = vanilla;
    wide.stats[kArmorClass] = { 15, 500, 0, 0, 10, 10 };         // wider rows than 1.14d's
    wide.stats[kDurability] = { 10, 150, 0, 0, 8, 0 };
    wide.stats[kMaxDurability] = { 10, 90, 0, 0, 8, 0 };

    const auto read = detail::field_width(wide, kDurability, 0x60);
    assert(read.bits == 10 && read.add == 150);
    assert(detail::field_width(wide, kDurability, 0x5f).bits == 8);              // 8 bits below 0x60, the row's add
    assert(detail::field_width(wide, kDurability, 0x5f).add == 150);
    assert(detail::field_width(ItemTables{}, kArmorClass, 0x60).bits == 11);    // no table: 1.14d's

    // 1.14d: durability is one 9-bit value (300 doesn't fit the old 8).
    Item item = armour();
    item.defense = 120; item.max_durability = 250; item.durability = 300;
    auto back = round_trip(item, vanilla, 0x60);
    assert(back.defense == 120 && back.max_durability == 250 && back.durability == 300 && back.sockets == 3);

    // Wider rows: values only their widths hold, and the fields after them still in place.
    item.defense = 3000; item.max_durability = 700; item.durability = 650;
    back = round_trip(item, wide, 0x60);
    assert(back.defense == 3000 && back.max_durability == 700 && back.durability == 650 && back.sockets == 3);
    item.defense = -400;                                                         // its add lets defence go below 0
    back = round_trip(item, wide, 0x60);
    assert(back.defense == -400);

    // Below 0x60 durability is 8 bits, the add still the row's.
    item.defense = 50; item.max_durability = 40; item.durability = 30;
    back = round_trip(item, wide, 0x5f);
    assert(back.defense == 50 && back.max_durability == 40 && back.durability == 30 && back.sockets == 3);

    // No max durability: no durability field at all.
    item.max_durability = 0; item.durability = 0;
    back = round_trip(item, wide, 0x60);
    assert(back.max_durability == 0 && back.durability == 0 && back.sockets == 3);
    std::puts("OK: an item's defence, durability and sockets go by their stat rows' widths (FUN_0062cbe0)");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "%s\n", error.what());
    return 1;
}
