// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: d2s mpq compcode
// FUN_0062cbe0 reads an item's defence, max durability, durability and
// socket count with ItemStatCost rows 31, 73, 72 and 194's Save Bits
// (less Save Add; durability 8 bits below version 0x60, the socket count
// no add), not fixed counts. Rows wider than 1.14d's move every field
// after them: the writer takes the same widths, so an armour crosses the
// View codec and a save whole. The frozen cases are game.exe's own reads
// (tools/emu/item_field_widths.py); the rest synthetic tables, no game data.
#include <d2s_items.hpp>
#include <d2s_write.hpp>

#include <cassert>
#include <cstddef>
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

// game.exe's answers (tools/emu/item_field_widths.py): rows 31, 72, 73, 194; raws, widths and values in read
// order (31, 73, 72, 194); kind 0 armour, 1 weapon, 2 neither; a width of 0 is a field not read.
struct Row { int bits, add, bits_109, add_109; };
struct Case { int version, kind, socketed; Row rows[4]; int raws[4]; int widths[4]; int values[4]; };
constexpr Case kCases[] = {
#include "item_field_widths_cases.inc"
};

// Each frozen case: d2d's widths for the fields game.exe read, the values they give, and the item through
// the writer and the reader at that version. Returns the failures.
int oracle_failures() {
    int failures = 0, index = 0;
    constexpr int kRows[] = { kArmorClass, kMaxDurability, kDurability, detail::kNumSocketsRow };   // read order
    for (const auto& row : kCases) {
        ItemTables tables;
        tables.armor = { "qui" };
        tables.weapons = { "axe" };
        tables.stats.resize(detail::kNumSocketsRow + 1);
        const int table_rows[] = { kArmorClass, kDurability, kMaxDurability, detail::kNumSocketsRow };
        for (int k = 0; k < 4; ++k) {
            auto& stat = tables.stats[std::size_t(table_rows[k])];
            stat.save_bits = row.rows[k].bits; stat.save_add = row.rows[k].add;
            stat.save_bits_109 = row.rows[k].bits_109; stat.save_add_109 = row.rows[k].add_109;
        }
        const auto version = std::uint32_t(row.version);
        for (int k = 0; k < 4; ++k) {
            if (!row.widths[k]) continue;
            const auto width = detail::field_width(tables, kRows[k], version);
            if (width.bits != row.widths[k] || row.raws[k] - width.add != row.values[k]) {
                std::printf("FAIL: case %d row %d: d2d %d bits less %d, game.exe %d bits, value %d\n", index, kRows[k], width.bits, width.add, row.widths[k], row.values[k]);
                ++failures;
            }
        }
        Item item = armour();
        item.code = row.kind == 0 ? "qui" : row.kind == 1 ? "axe" : "rin";
        item.socketed = row.socketed != 0;
        item.sockets = row.values[3];
        if (row.kind == 0) item.defense = row.values[0];
        if (row.kind != 2) { item.max_durability = row.values[1]; item.durability = row.values[2]; }
        const auto back = round_trip(item, tables, version);
        if (back.defense != item.defense || back.max_durability != item.max_durability || back.durability != item.durability || back.sockets != item.sockets) {
            std::printf("FAIL: case %d round trip: %d %d %d %d, made %d %d %d %d\n", index, back.defense, back.max_durability, back.durability, back.sockets,
                        item.defense, item.max_durability, item.durability, item.sockets);
            ++failures;
        }
        ++index;
    }
    return failures;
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
    if (const int failures = oracle_failures()) {
        std::printf("FAIL: %d of the frozen game.exe cases\n", failures);
        return 1;
    }
    std::puts("OK: an item's defence, durability and sockets go by their stat rows' widths (FUN_0062cbe0)");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "%s\n", error.what());
    return 1;
}
