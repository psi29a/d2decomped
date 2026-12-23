// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: d2s mpq compcode
// A save's items as FUN_0062fff0 writes them: tests/item_write_cases.inc has
// items and the bytes game.exe made of them (tools/emu/item_write.py). Values
// that don't fit take all ones, the item level is held to 1..99, and a run's
// missing partner is a 0 in its place, not the next stat in the list.
#include <d2s.hpp>
#include <d2s_items.hpp>
#include <d2s_write.hpp>

#include <array>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <string>
#include <string_view>
#include <vector>

using namespace d2d::d2s;

namespace {

struct WrittenStat { int stat, bits, add, param_bits; };
struct WrittenItem {
    const char* code;
    int kind;   // 1 armour, 2 weapon, 4 stackable, 8 charm, 16 body part, 32 book, 64 pictured, 128 takes sockets
    int version, location, slot, column, row, panel;
    std::uint32_t uid;
    int ilvl, quality, picture, class_affix, id;
    std::array<int, 2> rare;
    std::array<int, 6> affixes;   // prefix, suffix, ...
    int filled, socketed, sockets, runeword, runeword_id, named;
    const char* owner;
    std::array<std::uint32_t, 2> realm;
    int defense, max_durability, durability, quantity;
    std::vector<ItemProp> props;
    int set_lists;
    std::vector<std::vector<ItemProp>> set_props;
    std::vector<ItemProp> runeword_props;
    const char* bytes;            // from the item version on
};

#include "item_write_cases.inc"

ItemTables tables_of(const WrittenItem& expected) {
    ItemTables tables;
    for (const auto& row : kWrittenStats) {
        if (tables.stats.size() <= std::size_t(row.stat)) tables.stats.resize(std::size_t(row.stat) + 1);
        tables.stats[std::size_t(row.stat)] = { .save_bits = row.bits, .save_add = row.add, .param_bits = row.param_bits };
    }
    const std::array sets{ &tables.armor, &tables.weapons, &tables.stackable, &tables.charms, &tables.body_parts, &tables.books, &tables.pictured };
    for (std::size_t bit = 0; bit < sets.size(); ++bit)
        if (expected.kind >> bit & 1) sets[bit]->insert(expected.code);
    return tables;
}

Item item_of(const WrittenItem& expected) {
    Item item;
    item.code = expected.code;
    item.identified = true;
    item.version = expected.version;
    item.location = expected.location; item.slot = expected.slot; item.column = expected.column; item.row = expected.row; item.panel = expected.panel;
    item.uid = expected.uid; item.ilvl = expected.ilvl; item.quality = expected.quality;
    item.picture = expected.kind & 64 ? expected.picture : -1;
    item.class_affix = expected.class_affix;
    item.qsub = item.set_id = item.unique_id = expected.id;
    item.rare1 = expected.rare[0]; item.rare2 = expected.rare[1];
    item.prefix = expected.affixes[0]; item.suffix = expected.affixes[1];
    item.charm_prefix = item.prefix != 0;
    item.affixes = expected.affixes;
    item.tome = expected.affixes[1];
    item.socketed_items.resize(std::size_t(expected.filled));
    item.socketed = expected.socketed != 0; item.sockets = expected.sockets;
    item.runeword = expected.runeword != 0; item.runeword_id = expected.runeword_id & 0xfff; item.rw_extra = expected.runeword_id >> 12;
    item.personalized = expected.named != 0;
    if (item.personalized) item.owner = expected.owner;
    if (expected.realm[1] != 0) item.realm = { expected.realm[0], expected.realm[1], 0 };
    item.defense = expected.defense; item.max_durability = expected.max_durability; item.durability = expected.durability;
    item.quantity = expected.quantity;
    item.props = expected.props;
    item.main_props = item.props.size();
    if (item.runeword) item.props.insert(item.props.end(), expected.runeword_props.begin(), expected.runeword_props.end());
    if (item.quality == 5) {
        item.set_lists = expected.set_lists;
        for (const auto& list : expected.set_props) {
            item.set_list_sizes.push_back(list.size());
            item.set_props.insert(item.set_props.end(), list.begin(), list.end());
        }
    }
    return item;
}

std::string hex(const std::vector<std::byte>& bytes, std::size_t from, std::size_t count) {
    std::string text;
    for (std::size_t at = from; at < from + count && at < bytes.size(); ++at) {
        char pair[3];
        std::snprintf(pair, sizeof pair, "%02x", unsigned(bytes[at]));
        text += pair;
    }
    return text;
}

}  // namespace

int main() try {
    constexpr std::size_t kHead = 6;   // "JM" and the flags, FUN_006312b0's
    int failures = 0, index = 0;
    for (const auto& expected : kWrittenItems) {
        detail::BitWriter writer;
        detail::write_item(writer, item_of(expected), tables_of(expected));
        const std::string_view wanted = expected.bytes;
        if (const auto written = hex(writer.out, kHead, wanted.size() / 2); written != wanted) {
            std::fprintf(stderr, "FAIL case %d (%s, quality %d)\n  game.exe %s\n  d2d      %s\n", index, expected.code, expected.quality, expected.bytes, written.c_str());
            ++failures;
        }
        ++index;
    }

    // Fire damage max alone, then with its minimum: what's read back is what went in.
    ItemTables tables = tables_of(kWrittenItems[0]);
    Item ring;
    ring.code = "rin"; ring.identified = true; ring.quality = 4; ring.ilvl = 30;
    ring.props = { { 48, 0, 4 }, { 80, 0, 25 } };
    detail::BitWriter writer;
    detail::write_item(writer, ring, tables);
    detail::Bits bits{ writer.out, 0, kMaxVersion };
    const auto read = detail::item(bits, tables);
    if (read.props.size() != 3 || read.props[1].stat != 49 || read.props[1].value != 0 || read.props[2].stat != 80 || read.props[2].value != 25) {
        std::fprintf(stderr, "FAIL: a lone minimum fire damage broke the stats after it\n");
        ++failures;
    }
    if (failures) return 1;
    std::printf("ok: %d items\n", index);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "FAIL: %s\n", error.what());
    return 1;
}
