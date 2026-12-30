// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: d2s mpq compcode
// Parse a synthetic 1.14d .d2s header; reject malformed ones.
#include <character_name.hpp>
#include <compcode.hpp>
#include <d2s.hpp>
#include <d2s_items.hpp>
#include <d2s_write.hpp>
#include <mpq.hpp>
#include <txt.hpp>

#include <algorithm>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <exception>
#include <filesystem>
#include <fstream>
#include <ios>
#include <iterator>
#include <optional>
#include <span>
#include <stdexcept>
#include <string>
#include <unordered_map>
#include <utility>
#include <vector>

namespace {

std::vector<std::byte> make_save(std::uint32_t version, const char* name,
                                 std::uint8_t status, std::uint8_t cls,
                                 std::uint8_t level) {
    std::vector<std::byte> bytes(0x2FD);   // real saves are at least this long
    auto wr32 = [&](std::size_t off, std::uint32_t value) { std::memcpy(bytes.data() + off, &value, 4); };
    wr32(0x00, d2d::d2s::kMagic);
    wr32(0x04, version);
    wr32(0x08, std::uint32_t(bytes.size()));
    std::memcpy(bytes.data() + 0x14, name, std::strlen(name));
    bytes[0x24] = std::byte(status);
    bytes[0x28] = std::byte(cls);
    bytes[0x2B] = std::byte(level);
    bytes[0x25] = std::byte{15};
    wr32(0x30, 1625730359u);
    for (int i = 0; i < 16; ++i) { bytes[0x88 + i] = std::byte(i); bytes[0x98 + i] = std::byte{0xff}; }
    for (int i = 0; i < 16; ++i) wr32(0x38 + std::size_t(i) * 4, 0xffff);
    wr32(0x38, 0x8000 | 254);                          // F1: Tiger Strike, to the left button
    std::memcpy(bytes.data() + 0x14F, "Woo!", 4); bytes[0x153] = std::byte{ 6 };
    std::memcpy(bytes.data() + 0x279, "WS", 2);
    bytes[0x2C9] = std::byte{ 0x01 }; bytes[0x2CA] = std::byte{ 'w' };
    wr32(0x78, 251); wr32(0x7C, 261); wr32(0x80, 0); wr32(0x84, 264);
    return bytes;
}

bool throws(const std::vector<std::byte>& bytes) {
    try { d2d::d2s::parse_header(bytes); } catch (const std::runtime_error&) { return true; }
    return false;
}

constexpr std::size_t kItemFlagsByte = 2;   // after "JM": 32 bits
constexpr std::uint32_t kSimpleItem = 0x00200000;
constexpr std::size_t kItemLevelBit = 143;  // 7 bits; the writer's order (d2s_write.hpp) for a three-letter code

template <class Visit>
void each_own_item_level(std::vector<std::byte>& bytes, const d2d::d2s::ItemTables& item_tables, Visit visit) {
    const std::size_t items_end = d2d::d2s::parse_corpse(bytes, item_tables).begin;
    for (std::size_t item_at = d2d::d2s::parse_stats(bytes, item_tables).items_at; item_at + 20 < items_end; ++item_at) {
        if (bytes[item_at] != std::byte{ 'J' } || bytes[item_at + 1] != std::byte{ 'M' }) continue;
        std::uint32_t flags = 0;
        std::memcpy(&flags, bytes.data() + item_at + kItemFlagsByte, 4);
        const bool list = bytes[item_at + 4] == std::byte{ 'J' } && bytes[item_at + 5] == std::byte{ 'M' };   // "JM", how many, the first item
        if (list || (flags & kSimpleItem) != 0) continue;
        std::uint32_t word = 0;
        std::memcpy(&word, bytes.data() + item_at + kItemLevelBit / 8, 4);
        const int level = int(word >> (kItemLevelBit % 8) & 0x7f);
        word = (word & ~(0x7fu << (kItemLevelBit % 8))) | std::uint32_t(visit(level)) << (kItemLevelBit % 8);
        std::memcpy(bytes.data() + item_at + kItemLevelBit / 8, &word, 4);
    }
}

void sum_up(std::vector<std::byte>& bytes) {
    const std::uint32_t checksum = d2d::d2s::save_checksum(bytes);
    std::memcpy(bytes.data() + 0x0C, &checksum, 4);
}

d2d::d2s::Item worn_item(const char* code, int slot, int durability, int defense = -1) {
    d2d::d2s::Item item;
    item.code = code;
    item.location = 1;
    item.slot = slot;
    item.ilvl = 1;
    item.identified = true;
    item.defense = defense;
    item.max_durability = item.durability = durability;
    return item;
}

// A dressed character of each class with a dressed merc, and one as d2d wrote it before December 2026, its gear's
// level 0.
std::vector<std::pair<std::string, std::vector<std::byte>>> made_saves(const d2d::d2s::ItemTables& item_tables, const std::vector<d2d::compcode::Entry>& comp,
                                                                       const std::unordered_map<std::string, d2d::compcode::Piece>& pcs) {
    const std::vector<d2d::d2s::Item> gear{ worn_item("cap", 1, 12, 3), worn_item("hax", 4, 28), worn_item("lbt", 9, 12, 2) };
    const std::vector<d2d::d2s::Item> merc_gear{ worn_item("cap", 1, 12, 3) }, no_corpse;
    std::vector<d2d::compcode::Worn> worn;
    for (const auto& item : gear) worn.push_back({ item.slot, item.code });
    std::vector<std::pair<std::string, std::vector<std::byte>>> saves;
    for (int cls = 0; cls < 7; ++cls) {
        d2d::d2s::Header header;
        header.name = "Class" + std::string(1, char('A' + cls));
        header.cls = std::uint8_t(cls);
        header.level = 1;
        header.status = 0x20;
        header.difficulty = { 0x80, 0, 0 };
        header.appearance = d2d::compcode::look(comp, pcs, worn, d2d::compcode::LookTarget::save);
        header.tints = d2d::compcode::tints(pcs, worn);
        header.merc_seed = 0x5c096f0e;
        header.merc_type = 8;
        d2d::d2s::Stats stats;
        stats.values[d2d::d2s::kLevel] = 1;
        stats.values[d2d::d2s::kVit] = 20;
        stats.values[d2d::d2s::kLife] = stats.values[d2d::d2s::kMaxLife] = 50 << 8;
        saves.emplace_back(header.name, d2d::d2s::write_save({}, header, stats, gear, item_tables, &no_corpse, &merc_gear));
    }
    auto older = saves.front();
    older.first = "Older";
    int zeroed = 0;
    each_own_item_level(older.second, item_tables, [&](int level) { assert(level == 1); ++zeroed; return 0; });
    assert(zeroed == int(gear.size()));
    sum_up(older.second);
    saves.push_back(std::move(older));
    return saves;
}

}  // namespace

int main() try {
    {
        const auto saved = d2d::compcode::look({}, {}, {}, d2d::compcode::LookTarget::save);
        for (const auto component : saved) assert(component == 0xff);
    }
    assert(d2d::d2s::character_name_allows("", 'A') && !d2d::d2s::character_name_allows("", '-'));
    assert(d2d::d2s::character_name_allows("A", '-') && d2d::d2s::character_name_allows("A", '_'));
    assert(!d2d::d2s::character_name_allows("A-B", '_') && !d2d::d2s::character_name_allows("A", '\''));
    assert(!d2d::d2s::character_name_allows("A", '1') && !d2d::d2s::character_name_allows("A", ' '));
    assert(d2d::d2s::valid_character_name("Ab") && d2d::d2s::valid_character_name("A-B")
           && d2d::d2s::valid_character_name("Mule_abcd") && d2d::d2s::valid_character_name("AAAAAAAAAAAAAAA"));
    assert(!d2d::d2s::valid_character_name("") && !d2d::d2s::valid_character_name("X")
           && !d2d::d2s::valid_character_name("AAAAAAAAAAAAAAAA") && !d2d::d2s::valid_character_name("_Mule")
           && !d2d::d2s::valid_character_name("Mule_") && !d2d::d2s::valid_character_name("a-b-c")
           && !d2d::d2s::valid_character_name("O'Neil") && !d2d::d2s::valid_character_name("Bob Bitchen")
           && !d2d::d2s::valid_character_name("A1"));

    // Convert to Expansion (FUN_0043caa0): status bit 0x20 and the checksum again, on 1.09+ saves only.
    {
        std::vector<std::byte> save(0x14f, std::byte{ 0 });
        const std::uint32_t magic = d2d::d2s::kMagic, version = 0x60, old_version = 0x5b;
        std::memcpy(save.data(), &magic, 4);
        std::memcpy(save.data() + 4, &version, 4);
        save[0x24] = std::byte{ 0x04 };                                                   // hardcore, classic
        auto converted = save;
        assert(d2d::d2s::convert_to_expansion(converted) && converted[0x24] == std::byte{ 0x24 });
        std::uint32_t sum = 0;
        std::memcpy(&sum, converted.data() + 0x0C, 4);
        assert(sum == d2d::d2s::save_checksum(converted) && sum != 0);
        auto old = save;
        std::memcpy(old.data() + 4, &old_version, 4);
        assert(!d2d::d2s::convert_to_expansion(old) && old[0x24] == std::byte{ 0x04 });   // before 0x5c: not here
        auto short_save = std::move(save);
        short_save.pop_back();
        assert(!d2d::d2s::convert_to_expansion(short_save));
    }

    // A game.exe host's ground item (S->C 0x9c, live 2026-10-04): gold, the
    // net layout (no JM, x / y 16 bits on the ground, the amount 1 + 12 bits
    // right after the code: FUN_0062a970 reads no socket count for it).
    {
        const std::uint8_t packet[] = { 0x9c, 0x00, 0x18, 0x10, 0xd3, 0x03, 0x00, 0x00, 0x10, 0x00, 0xa0, 0x00,
                                        0x65, 0x0c, 0x53, 0xc2, 0xc6, 0xe2, 0x8c, 0x8d, 0x0c, 0xc4, 0x0a, 0x00 };
        const auto net = d2d::d2s::parse_net_item(std::as_bytes(std::span(packet)).subspan(8), d2d::d2s::ItemTables{});
        assert(net && net->item.code == "gld" && net->x == 4760 && net->y == 5686 && net->gold == 43 && net->item.location == 3);
    }
    // Hardcore expansion Assassin, level 42, 15-char name (max + NUL pad).
    const auto header = d2d::d2s::parse_header(make_save(96, "Shadowdancerxyz", 0x24, 6, 42));
    assert(header.version == 96);
    assert(header.name == "Shadowdancerxyz");
    assert(header.cls == 6 && header.level == 42);
    assert(header.hardcore() && header.expansion() && !header.died());
    assert(header.progression == 15 && header.last_played == 1625730359u);
    assert(header.appearance[0] == 0 && header.appearance[5] == 5 && header.tints[3] == 0xff);
    assert(!header.quest_flag(0, 1, 0));                  // none done
    assert(!header.waypoint(0, 0));                       // none lit
    assert(header.hotkeys[0] == (0x8000u | 254) && header.hotkeys[1] == 0xffff);
    assert(header.left_skill == 251 && header.right_skill == 261 && header.left_swap == 0 && header.right_swap == 264);
    // The act: the low 7 bits of the played difficulty's byte; 5 or more is act 1 (FUN_0056a090).
    for (const auto& [byte, act] : { std::pair{ 0x83, 3 }, std::pair{ 0x84, 4 }, std::pair{ 0x85, 0 }, std::pair{ 0x8b, 0 } }) {
        d2d::d2s::Header played;
        played.difficulty = { std::uint8_t(byte), 0, 0 };
        assert(played.active_act() == act);
    }

    // A bad section refuses the save (FUN_0056b180), which is still listed; one never played has none.
    const auto broken = [](std::size_t off, int value) {
        auto bytes = make_save(96, "Broken", 0x20, 3, 9);
        bytes[off] = std::byte(value);
        return bytes;
    };
    for (const auto& [off, value] : { std::pair{ 0x14F, 0 }, std::pair{ 0x153, 5 }, std::pair{ 0x155, 1 }, std::pair{ 0x279, 0 }, std::pair{ 0x281, 1 }, std::pair{ 0x2B1, 3 }, std::pair{ 0x2C9, 0 }, std::pair{ 0x2CA, 0 } }) {
        const auto bytes = broken(std::size_t(off), value);
        const auto listed = d2d::d2s::unsupported_save_header(bytes);
        assert(throws(bytes) && listed && listed->name == "Broken" && listed->cls == 3 && listed->refused == d2d::d2s::kDamagedReason);
    }
    {
        auto bytes = make_save(96, "Broken", 0x20, 3, 9);
        for (const std::size_t slot : { 0x281u, 0x299u, 0x2B1u }) { bytes[slot] = slot == 0x281u ? std::byte{ 2 } : std::byte{ 1 }; bytes[slot + 1] = std::byte{ 1 }; }
        assert(!throws(bytes) && !d2d::d2s::unsupported_save_header(bytes));
        bytes.pop_back();
        assert(throws(bytes));
        bytes[0x24] = std::byte{ 0x21 };
        assert(!throws(bytes) && !d2d::d2s::unsupported_save_header(bytes));
        assert(d2d::d2s::parse_header(bytes).status == 0x20);      // written back, it's a played one
    }

    // Full 16 bytes with no NUL must not read past the field.
    auto full = make_save(96, "ABCDEFGHIJKLMNOP", 0, 0, 1);
    full[0x24] = std::byte{'Z'};
    assert(d2d::d2s::parse_header(full).name == "ABCDEFGHIJKLMNOP");

    auto bad_magic = make_save(96, "a", 0, 0, 1);
    bad_magic[0] = std::byte{0};
    assert(throws(bad_magic));
    assert(throws(make_save(97, "a", 0, 0, 1)));    // D2R layout
    for (const std::uint32_t version : { 71u, 87u, 92u, 94u }) assert(throws(make_save(version, "a", 0, 0, 1)));   // before 1.10
    assert(!throws(make_save(95, "a", 0, 0, 1)));
    // Those are still read far enough to be listed (FUN_0043c8a0), and nothing else is.
    {
        const auto late = d2d::d2s::unsupported_save_header(make_save(92, "Nine", 0x20, 5, 33));
        assert(late && late->name == "Nine" && late->cls == 5 && late->level == 33 && late->expansion() && late->refused == d2d::d2s::kTooOldReason);
        auto bytes = make_save(71, "", 0, 0, 0);
        std::memcpy(bytes.data() + 0x08, "Early", 6);
        bytes[0x18] = std::byte{ 0x04 }; bytes[0x22] = std::byte{ 3 }; bytes[0x24] = std::byte{ 12 };
        const auto early = d2d::d2s::unsupported_save_header(bytes);
        assert(early && early->name == "Early" && early->cls == 3 && early->level == 12 && early->hardcore());
        assert(!d2d::d2s::unsupported_save_header(make_save(96, "a", 0, 0, 1)) && !d2d::d2s::unsupported_save_header(make_save(97, "a", 0, 0, 1)));
        assert(!d2d::d2s::unsupported_save_header(std::span(bytes).first(0x81)));
    }
    assert(throws(make_save(96, "a", 0, 7, 1)));    // no class 7
    assert(throws(make_save(96, "",  0, 0, 1)));
    assert(throws(std::vector<std::byte>(0x20)));   // truncated
    assert(throws(std::vector<std::byte>(0xA7)));   // cut inside tints[]

    // Item list: one hand-built simple item (a stack-less "hp1" potion in
    // the belt), bit for bit, then the real saves when they're around.
    {
        std::vector<std::byte> bytes(0x2FD + 4 + 14);
        bytes[4] = std::byte{ 0x60 };          // save version 96 (1.14d): the item reader's version checks
        std::size_t bit = (0x2FD + 4) * 8;
        auto put = [&](std::uint32_t value, int bits) {
            for (int i = 0; i < bits; ++i, ++bit)
                if (value >> i & 1) bytes[bit >> 3] |= std::byte(1 << (bit & 7));
        };
        std::memcpy(bytes.data() + 0x2FD, "JM\x01\x00", 4);
        put(0x4d4a, 16);
        put(1u << 21 | 1u << 4, 32);         // simple, identified
        put(101, 10);                        // item version
        put(2, 3); put(0, 4); put(3, 4); put(0, 4); put(0, 3);   // belt, col 3
        for (char letter : std::string("hp1 ")) put(std::uint8_t(letter), 8);
        put(0, 3);                           // no socketed items
        const auto items = d2d::d2s::parse_items(bytes, d2d::d2s::ItemTables{});
        assert(items.size() == 1);
        assert(items[0].code == "hp1" && items[0].simple && items[0].identified);
        assert(items[0].location == 2 && items[0].column == 3);
    }
    // A compact questdiffcheck item (FUN_0062a970): its difficulty (stat
    // 0x164, 2 bits) right after the code, then the realm bit; no socket
    // count. Read, then written back bit for bit.
    {
        std::vector<std::byte> bytes(0x2FD + 4 + 14);
        bytes[4] = std::byte{ 0x60 };          // save version 96 (1.14d): the item reader's version checks
        std::size_t bit = (0x2FD + 4) * 8;
        auto put = [&](std::uint32_t value, int bits) {
            for (int i = 0; i < bits; ++i, ++bit)
                if (value >> i & 1) bytes[bit >> 3] |= std::byte(1 << (bit & 7));
        };
        std::memcpy(bytes.data() + 0x2FD, "JM\x01\x00", 4);
        put(0x4d4a, 16);
        put(1u << 21 | 1u << 4, 32);
        put(101, 10);
        put(0, 3); put(0, 4); put(2, 4); put(1, 4); put(1, 3);   // inventory, 2, 1
        for (char letter : std::string("bks ")) put(std::uint8_t(letter), 8);
        put(2, 2);                           // Hell
        put(0, 1);                           // no realm data
        d2d::d2s::ItemTables item_tables;
        item_tables.quest_difficulty.insert("bks");
        item_tables.stats.resize(d2d::d2s::kQuestItemDifficulty + 1);
        item_tables.stats[d2d::d2s::kQuestItemDifficulty].save_bits = 2;
        const auto items = d2d::d2s::parse_items(bytes, item_tables);
        assert(items.size() == 1 && items[0].code == "bks" && items[0].quest_difficulty == 2 && items[0].socketed_items.empty());
        d2d::d2s::Item full_item;                                       // a full item keeps it in its props (stat 356)
        full_item.props.push_back({ .stat = 356, .value = 1 });
        assert(d2d::d2s::quest_difficulty_of(items[0]) == 2 && d2d::d2s::quest_difficulty_of(full_item) == 1 && d2d::d2s::quest_difficulty_of(d2d::d2s::Item{}) == -1);
        d2d::d2s::detail::BitWriter writer;
        d2d::d2s::detail::write_item(writer, items[0], item_tables);
        writer.align();
        auto expected = std::span(bytes).subspan(0x2FD + 4, writer.out.size());
        expected[4] |= std::byte{ 1 << 7 };  // write_item sets flag 23, as every real save has it
        assert(std::ranges::equal(writer.out, expected));
    }
    // An extended item's realm flag (FUN_0062cbe0, save version > 0x56): set,
    // three words follow past 0x5d, and the next item still starts on its
    // own "JM". Read, then written back, its third word 0.
    {
        std::vector<std::byte> bytes(0x2FD + 4 + 64);
        bytes[4] = std::byte{ 0x60 };
        std::size_t bit = (0x2FD + 4) * 8;
        auto put = [&](std::uint32_t value, int bits) {
            for (int i = 0; i < bits; ++i, ++bit)
                if (value >> i & 1) bytes[bit >> 3] |= std::byte(1 << (bit & 7));
        };
        auto align = [&] { bit = (bit + 7) & ~std::size_t(7); };
        std::memcpy(bytes.data() + 0x2FD, "JM\x02\x00", 4);
        put(0x4d4a, 16);
        put(1u << 23 | 1u << 4, 32);         // extended, identified
        put(101, 10);
        put(0, 3); put(0, 4); put(2, 4); put(1, 4); put(1, 3);
        for (char letter : std::string("hax ")) put(std::uint8_t(letter), 8);
        put(0, 3);                           // no socketed items
        put(0x12345678, 32);                 // seed
        put(5, 7); put(2, 4);                // ilvl 5, normal
        put(0, 1); put(0, 1);                // no picture, no class affix
        put(1, 1);                           // realm data
        put(0xaaaaaaaa, 32); put(0xbbbbbbbb, 32);
        const std::size_t third_word = bit;
        put(0xcccccccc, 32);
        put(0x1ff, 9);                       // no properties
        align();
        const std::size_t first_end = bit / 8;
        put(0x4d4a, 16);
        put(1u << 23 | 1u << 21 | 1u << 4, 32);
        put(101, 10);
        put(2, 3); put(0, 4); put(3, 4); put(0, 4); put(0, 3);
        for (char letter : std::string("hp1 ")) put(std::uint8_t(letter), 8);
        put(0, 1);                           // no realm data
        const auto items = d2d::d2s::parse_items(bytes, d2d::d2s::ItemTables{});
        assert(items.size() == 2 && items[0].code == "hax" && items[1].code == "hp1");
        assert((items[0].realm == std::vector<std::uint32_t>{ 0xaaaaaaaa, 0xbbbbbbbb, 0xcccccccc }));
        d2d::d2s::detail::BitWriter writer;
        d2d::d2s::detail::write_item(writer, items[0], d2d::d2s::ItemTables{}, 0x60);
        writer.align();
        auto wanted = bytes;                 // FUN_0062fff0 writes the third word as 0
        for (std::size_t at = third_word; at < third_word + 32; ++at) wanted[at >> 3] &= ~std::byte(1 << (at & 7));
        assert(std::ranges::equal(writer.out, std::span(wanted).subspan(0x2FD + 4, first_end - (0x2FD + 4))));
    }
    // Durability is 8 bits up to save version 0x5f, 9 from 0x60 (FUN_0062cbe0):
    // a version 95 armour's next field starts right after the 8.
    {
        std::vector<std::byte> bytes(0x2FD + 4 + 32);
        bytes[4] = std::byte{ 95 };
        std::size_t bit = (0x2FD + 4) * 8;
        auto put = [&](std::uint32_t value, int bits) {
            for (int i = 0; i < bits; ++i, ++bit)
                if (value >> i & 1) bytes[bit >> 3] |= std::byte(1 << (bit & 7));
        };
        std::memcpy(bytes.data() + 0x2FD, "JM\x01\x00", 4);
        put(0x4d4a, 16);
        put(1u << 23 | 1u << 4, 32);
        put(101, 10);
        put(1, 3); put(1, 4); put(0, 4); put(0, 4); put(0, 3);   // worn on the head
        for (char letter : std::string("cap ")) put(std::uint8_t(letter), 8);
        put(0, 3); put(7, 32); put(1, 7); put(2, 4); put(0, 1); put(0, 1);
        put(0, 1);                           // no realm data
        put(13, 11);                         // defence 3
        put(12, 8); put(10, 8);              // max durability 12, durability 10: 8 bits
        put(0x1ff, 9);
        d2d::d2s::ItemTables item_tables;
        item_tables.armor.insert("cap");
        const auto items = d2d::d2s::parse_items(bytes, item_tables);
        assert(items.size() == 1 && items[0].defense == 3 && items[0].max_durability == 12 && items[0].durability == 10);
        d2d::d2s::detail::BitWriter writer;
        d2d::d2s::detail::write_item(writer, items[0], item_tables, 95);
        writer.align();
        assert(std::ranges::equal(writer.out, std::span(bytes).subspan(0x2FD + 4, writer.out.size())));
    }
    // Normal quality (FUN_0062cbe0): a charm has 1 bit, then an 11-bit
    // prefix (set) or suffix; a body part not a player's has 10 bits; a
    // book or scroll (ItemTypes 18 / 22) 5. Read, then written back bit for
    // bit. No game files.
    {
        std::vector<std::byte> bytes(0x2FD + 4 + 96);
        bytes[4] = std::byte{ 0x60 };
        std::size_t bit = (0x2FD + 4) * 8;
        auto put = [&](std::uint32_t value, int bits) {
            for (int i = 0; i < bits; ++i, ++bit)
                if (value >> i & 1) bytes[bit >> 3] |= std::byte(1 << (bit & 7));
        };
        auto align = [&] { bit = (bit + 7) & ~std::size_t(7); };
        std::memcpy(bytes.data() + 0x2FD, "JM\x03\x00", 4);
        const std::size_t first_start = bit / 8;
        for (const char* code : { "cm1 ", "hrt ", "tbk " }) {
            put(0x4d4a, 16);
            put(1u << 23 | 1u << 4, 32);     // extended, identified
            put(101, 10);
            put(0, 3); put(0, 4); put(2, 4); put(1, 4); put(1, 3);
            for (char letter : std::string(code)) put(std::uint8_t(letter), 8);
            put(0, 3); put(0x1234, 32); put(5, 7); put(2, 4);   // seed, ilvl 5, normal
            put(0, 1); put(0, 1);            // no picture, no class affix
            if (code[0] == 'c') { put(1, 1); put(300, 11); }   // the prefix 300
            else if (code[0] == 'h') put(0x2a5, 10);
            else put(17, 5);                 // a book's 5 bits
            put(0, 1);                       // no realm data
            put(0x1ff, 9);
            align();
        }
        d2d::d2s::ItemTables item_tables;
        item_tables.charms.insert("cm1");
        item_tables.body_parts.insert("hrt");
        item_tables.books.insert("tbk");
        const auto items = d2d::d2s::parse_items(bytes, item_tables);
        assert(items.size() == 3 && items[0].charm_prefix && items[0].prefix == 300 && items[0].suffix == 0);
        assert(items[1].code == "hrt" && items[1].qsub == 0x2a5);
        assert(items[2].code == "tbk" && items[2].tome == 17);
        d2d::d2s::detail::BitWriter writer;
        for (const auto& item : items) { d2d::d2s::detail::write_item(writer, item, item_tables, 0x60); writer.align(); }
        assert(std::ranges::equal(writer.out, std::span(bytes).subspan(first_start, writer.out.size())));
        assert(first_start + writer.out.size() == bit / 8);
    }
    // A potion's quantity is not the save's 9-bit field unless the code is
    // stackable (d2s_write.hpp). hp1 is not, so a pile count adds no bits.
    // Marking it stackable inserts those 9 bits. No game files.
    {
        auto written = [](int quantity, bool stackable) {
            d2d::d2s::Item potion;
            potion.code = "hp1";
            potion.quality = 2;
            potion.quantity = quantity;
            d2d::d2s::ItemTables tables;
            if (stackable) tables.stackable.insert("hp1");
            d2d::d2s::detail::BitWriter writer;
            d2d::d2s::detail::write_item(writer, potion, tables);
            return writer;
        };
        // The property list ends in 0x1ff, so the last set bit is the end of
        // the item. Alignment zeros after that are not part of the field.
        auto payload_bits = [](const d2d::d2s::detail::BitWriter& writer) {
            std::size_t last = 0;
            for (std::size_t index = 0; index < writer.pos; ++index)
                if ((std::uint8_t(writer.out[index >> 3]) >> (index & 7)) & 1) last = index;
            return last + 1;
        };
        const auto plain = written(-1, false);
        const auto counted = written(50, false);
        assert(plain.out == counted.out);
        const auto stacked = written(50, true);
        assert(payload_bits(stacked) == payload_bits(plain) + 9);
    }
    {
        const char* saves_env = std::getenv("D2_SAVES_DIR");
        const char* mpq_env = std::getenv("D2_MPQ_DIR");
        const char* patch_env = std::getenv("D2_PATCH_INSTALLER");
        namespace fs = std::filesystem;
        const fs::path mpq_dir = mpq_env ? fs::path(mpq_env)
            : fs::path(std::getenv("HOME") ? std::getenv("HOME") : "") / "Workspace/private/diablo2";
        if (!patch_env || !fs::exists(mpq_dir / "d2data.mpq")) {
            std::printf("SKIP: real items need D2_MPQ_DIR and D2_PATCH_INSTALLER\n");
        } else {
            d2d::mpq::Stack stack;
            stack.push_installer(patch_env);                // ItemStatCost.txt is 1.14d-only
            if (fs::exists(mpq_dir / "d2exp.mpq")) stack.push(mpq_dir / "d2exp.mpq");
            stack.push(mpq_dir / "d2data.mpq");
            auto tab = [&](const char* name) {
                return d2d::txt::Table(stack.read(std::string(R"(data\global\excel\)") + name + ".txt"));
            };
            const auto item_types = tab("ItemTypes");
            const auto item_tables = d2d::d2s::ItemTables::from(tab("ItemStatCost"), tab("armor"),
                                                      tab("weapons"), tab("misc"), &item_types);
            const auto comp = d2d::compcode::build(tab("ItemTypes"), tab("weapons"), tab("armor"), tab("misc"));
            const auto pcs = d2d::compcode::pieces(tab("weapons"), tab("armor"), tab("misc"));
            auto col = [&](const char* name, const char* column, bool all) {
                std::vector<std::string> values;
                const d2d::txt::Table table(stack.read(std::string(R"(data\global\excel\)") + name + ".txt"), all);
                for (std::size_t row = 0; row < table.size(); ++row) values.emplace_back(table.get(row, column));
                return values;
            };
            const d2d::compcode::Colours colours{ col("Colors", "Code", false), col("UniqueItems", "chrtransform", false),
                col("SetItems", "chrtransform", false), col("MagicPrefix", "transformcolor", true),
                col("MagicSuffix", "transformcolor", true), col("AutoMagic", "transformcolor", true),
                d2d::compcode::gem_colours(tab("ItemTypes"), tab("misc"), tab("gems")) };
            // Your own saves too, from D2_SAVES_DIR.
            std::vector<std::pair<std::string, std::vector<std::byte>>> saves = made_saves(item_tables, comp, pcs);
            if (saves_env)
                for (const auto& entry : fs::directory_iterator(saves_env)) {
                    if (entry.path().extension() != ".d2s") continue;
                    std::ifstream file(entry.path(), std::ios::binary);
                    const std::vector<char> raw{std::istreambuf_iterator<char>(file), {}};
                    const auto bytes = std::as_bytes(std::span(raw));
                    saves.emplace_back(entry.path().filename().string(), std::vector<std::byte>(bytes.begin(), bytes.end()));
                }
            int merc_gear = 0;
            for (const auto& [save_name, bytes] : saves) {
                const auto stats = d2d::d2s::parse_stats(bytes, item_tables);
                const auto hdr = d2d::d2s::parse_header(bytes);
                assert(stats.get(d2d::d2s::kLevel) == hdr.level);      // two copies agree
                // Level 80+ characters: Den of Evil (1) and Andariel (6)
                // done in Normal; the flags past the last quest are clear.
                if (hdr.level >= 80) {
                    assert(hdr.quest_flag(0, 1, 0) && hdr.quest_flag(0, 6, 0));
                    assert(hdr.waypoint(0, 0) && hdr.waypoint(0, 1));    // town + Cold Plains
                }
                assert(stats.fixed(d2d::d2s::kMaxLife) > 0 && stats.get(d2d::d2s::kVit) > 0);
                assert(bytes[stats.items_at] == std::byte{'J'} && bytes[stats.items_at + 1] == std::byte{'M'});
                const auto items = d2d::d2s::parse_items(bytes, item_tables);
                // The merc's gear (after "jf"): worn on the head, torso or hands.
                if (hdr.merc_seed) {
                    const auto merc_items = d2d::d2s::parse_merc_items(bytes, item_tables);
                    for (const auto& item : merc_items) assert(item.location == 1 && (item.slot == 1 || item.slot == 3 || item.slot == 4 || item.slot == 5));
                    merc_gear += int(merc_items.size());
                }
                // The look, from what's worn, is the header's (compcode::look).
                {
                    std::vector<d2d::compcode::Worn> worn;
                    for (const auto& item : items)
                        if (item.location == 1)
                            worn.push_back({ item.slot, item.code, colours.of(item.quality, item.unique_id, item.set_id, item.prefix, item.suffix, item.affixes, item.class_affix,
                                                                       item.socketed && !item.socketed_items.empty() ? item.socketed_items[0].code : std::string{}) });
                    const auto appearance = d2d::compcode::look(comp, pcs, worn, d2d::compcode::LookTarget::save);
                    // Older d2d saves can explicitly encode lit bare body layers.
                    assert(appearance == hdr.appearance || d2d::compcode::look(comp, pcs, worn) == hdr.appearance);
                    // The tints too (compcode::tints).
                    const auto tints = d2d::compcode::tints(pcs, worn);
                    for (std::size_t layer = 0; layer < 16; ++layer)
                        if (tints[layer] != hdr.tints[layer]) std::printf("tint %s layer %zu: %02x, save %02x\n", save_name.c_str(), layer, tints[layer], hdr.tints[layer]);
                    assert(tints == hdr.tints);
                }
                int equipped = 0;
                for (const auto& item : items) {
                    assert(!item.code.empty());
                    equipped += item.location == 1;
                    if (item.quality == 4) assert(item.prefix || item.suffix);     // magic: named by affix
                    if (item.quality == 6 || item.quality == 8) assert(item.rare1 && item.rare2);
                    if (item.quality == 5) assert(item.set_id >= 0);
                }
                assert(items.size() > 0 && (equipped > 0 || d2d::d2s::parse_corpse(bytes, item_tables).has));   // a death leaves the worn on the corpse
                // Written back (d2s_write.hpp), the same bytes. d2d's own saves from before it
                // wrote game.exe's +0x34 (0xffffffff) and item levels (FUN_0062fff0: 1..99) mend.
                const auto again = d2d::d2s::write_save(bytes, hdr, stats, items, item_tables);
                std::vector<std::byte> expected(bytes.begin(), bytes.end());
                assert(expected.size() > 0x38);
                std::memset(expected.data() + 0x34, 0xff, 4);
                each_own_item_level(expected, item_tables, [](int level) { return std::clamp(level, 1, 99); });
                sum_up(expected);
                if (again.size() != expected.size() || !std::equal(again.begin(), again.end(), expected.begin())) {
                    std::size_t offset = 0;
                    while (offset < std::min(again.size(), expected.size()) && again[offset] == expected[offset]) ++offset;
                    std::printf("%s: written back differs at 0x%zx (sizes %zu / %zu)\n", save_name.c_str(),
                                offset, again.size(), bytes.size());
                    assert(false);
                }
                // A corpse holding the worn items, written and read back; and
                // taken away again: the save as it was.
                {
                    const auto had = d2d::d2s::parse_corpse(bytes, item_tables);
                    std::vector<d2d::d2s::Item> worn;
                    for (const auto& item : items) if (item.location == 1) worn.push_back(item);
                    const auto with = d2d::d2s::write_save(bytes, hdr, stats, items, item_tables, &worn);
                    const auto corpse = d2d::d2s::parse_corpse(with, item_tables);
                    assert(corpse.has == !worn.empty() && corpse.items.size() == worn.size());
                    for (std::size_t k = 0; k < worn.size(); ++k) assert(corpse.items[k].code == worn[k].code);
                    const std::vector<d2d::d2s::Item> none;
                    const auto without = d2d::d2s::write_save(with, hdr, stats, items, item_tables, had.has ? &had.items : &none);
                    assert(without.size() == expected.size() && std::equal(without.begin(), without.end(), expected.begin()));
                    assert(d2d::d2s::parse_items(with, item_tables).size() == items.size());
                }
                // Changed (gold, a level, an item moved, a new one), written
                // and read back: what was changed, and the rest intact.
                {
                    auto header2 = hdr; auto st2 = stats; auto items2 = items;
                    st2.values[d2d::d2s::kGold] = 12345; st2.values[d2d::d2s::kLevel] = header2.level = 97;
                    d2d::d2s::Item potion; potion.code = "hp1"; potion.simple = potion.identified = true; potion.location = 2; potion.column = 3;
                    items2.push_back(std::move(potion));
                    const auto written = d2d::d2s::write_save(bytes, header2, st2, items2, item_tables);
                    const auto back = d2d::d2s::parse_items(written, item_tables);
                    const auto st3 = d2d::d2s::parse_stats(written, item_tables);
                    assert(back.size() == items.size() + 1 && back.back().code == "hp1" && back.back().column == 3);
                    assert(st3.get(d2d::d2s::kGold) == 12345 && d2d::d2s::parse_header(written).level == 97);
                    assert(d2d::d2s::save_checksum(written) == [&] { std::uint32_t stored; std::memcpy(&stored, written.data() + 0x0C, 4); return stored; }());
                }
            }
            // A character made in d2d (no file yet): a fresh header.
            {
                d2d::d2s::Header fresh_header; fresh_header.name = "Fresh"; fresh_header.cls = std::uint8_t(d2d::d2s::kBarbarian); fresh_header.level = 1; fresh_header.status = 0x20;
                fresh_header.appearance.fill(0xff); fresh_header.tints.fill(0xff); fresh_header.difficulty = { 0x80, 0, 0 };
                fresh_header.intros = { 1, 2, 3 }; fresh_header.congrats = { 4, 5, std::uint64_t{ 1 } << 34 };   // FUN_00569490's +0x2CD / +0x2E5
                d2d::d2s::Stats fresh_stats; fresh_stats.values[d2d::d2s::kStr] = 30; fresh_stats.values[d2d::d2s::kLevel] = 1; fresh_stats.values[d2d::d2s::kLife] = 55 << 8;
                d2d::d2s::Item axe; axe.code = "hax"; axe.location = 1; axe.slot = 4; axe.quality = 2; axe.ilvl = 1;
                axe.identified = true; axe.max_durability = axe.durability = 28;
                const auto written = d2d::d2s::write_save({}, fresh_header, fresh_stats, { axe }, item_tables);
                const auto reparsed = d2d::d2s::parse_header(written);
                assert(std::uint8_t(written[0x34]) == 0xff && std::uint8_t(written[0x37]) == 0xff);   // FUN_00568f20's constant
                const auto items = d2d::d2s::parse_items(written, item_tables);
                assert(reparsed.name == "Fresh" && reparsed.cls == 4 && reparsed.expansion() && reparsed.active_difficulty() == 0);
                assert(reparsed.intros == fresh_header.intros && reparsed.congrats == fresh_header.congrats);
                assert(d2d::d2s::parse_stats(written, item_tables).get(d2d::d2s::kStr) == 30);
                assert(items.size() == 1 && items[0].code == "hax" && items[0].durability == 28 && items[0].slot == 4);
                // game.exe steps over "if" by +0x2A (FUN_0056a710): 30 skill bytes, then "JM".
                assert(written[0x29] == std::byte{ 0x10 } && written[0x2A] == std::byte{ 0x1E });
                const auto if_at = std::ranges::search(written, std::array{ std::byte{ 'i' }, std::byte{ 'f' } }).begin() - written.begin();
                assert(written[std::size_t(if_at) + 2 + 0x1E] == std::byte{ 'J' } && written[std::size_t(if_at) + 3 + 0x1E] == std::byte{ 'M' });
                // Then a merc hired and dressed (issue #139): written over that
                // file, "jf" gets its "JM" list (FUN_005699a0), the golem's
                // "kf" stays after it; with no merc list given, it's kept.
                auto hired = std::move(fresh_header); hired.merc_seed = 0x5c096f0e; hired.merc_type = 8; hired.merc_name = 18;
                d2d::d2s::Item cap; cap.code = "cap"; cap.location = 1; cap.slot = 1; cap.quality = 2; cap.ilvl = 1;
                cap.identified = true; cap.defense = 3; cap.max_durability = cap.durability = 12;
                const std::vector<d2d::d2s::Item> merc_worn{ std::move(cap) };
                const auto with_merc = d2d::d2s::write_save(written, hired, fresh_stats, { axe }, item_tables, nullptr, &merc_worn);
                const auto merc_back = d2d::d2s::parse_merc(with_merc, item_tables);
                assert(merc_back.has && merc_back.items.size() == 1 && merc_back.items[0].code == "cap" && merc_back.items[0].slot == 1);
                assert(with_merc.size() == merc_back.end + 3 && with_merc[merc_back.end] == std::byte{ 'k' } && with_merc[merc_back.end + 1] == std::byte{ 'f' });
                const auto kept = d2d::d2s::write_save(with_merc, hired, fresh_stats, { axe }, item_tables);
                assert(d2d::d2s::parse_merc_items(kept, item_tables).size() == 1);
                const std::vector<d2d::d2s::Item> no_corpse;
                const auto undressed = d2d::d2s::write_save(with_merc, hired, fresh_stats, { axe }, item_tables, &no_corpse, &no_corpse);
                const auto bare = d2d::d2s::parse_merc(undressed, item_tables);
                assert(bare.has && bare.items.empty() && bare.end == bare.begin + 6 && undressed.size() == bare.end + 3);
                // The Iron Golem's item after "kf" (FUN_00569a00): written, read back, kept by a save that isn't told, let go.
                d2d::d2s::Item sword; sword.code = "crs"; sword.location = 1; sword.slot = 4; sword.quality = 2; sword.ilvl = 20;
                sword.identified = true; sword.max_durability = sword.durability = 20;
                sword.socketed = true; sword.sockets = 2;
                for (int filler = 0; filler < 2; ++filler) {
                    d2d::d2s::Item ruby; ruby.code = "gcr"; ruby.location = 6; ruby.quality = 2; ruby.ilvl = 1; ruby.identified = true; ruby.column = filler;
                    sword.socketed_items.push_back(std::move(ruby));
                }
                const std::optional<d2d::d2s::Item> golem{ std::move(sword) }, no_golem;
                for (const auto& from : { std::vector<std::byte>{}, written, with_merc }) {
                    const auto with_golem = d2d::d2s::write_save(from, hired, fresh_stats, { axe }, item_tables, &no_corpse, &merc_worn, &golem);
                    const auto golem_back = d2d::d2s::parse_golem(with_golem, item_tables);
                    assert(golem_back.has && golem_back.item && golem_back.end == with_golem.size());
                    assert(golem_back.item->code == "crs" && golem_back.item->durability == 20 && golem_back.item->socketed_items.size() == 2 && golem_back.item->socketed_items[1].code == "gcr");
                    assert(d2d::d2s::parse_items(with_golem, item_tables).size() == 1 && d2d::d2s::parse_merc_items(with_golem, item_tables).size() == 1);
                    assert(d2d::d2s::write_save(with_golem, hired, fresh_stats, { axe }, item_tables, &no_corpse, &merc_worn, &golem_back.item) == with_golem);
                    assert(d2d::d2s::write_save(with_golem, hired, fresh_stats, { axe }, item_tables, &no_corpse, &merc_worn) == with_golem);
                    const auto gone = d2d::d2s::write_save(with_golem, hired, fresh_stats, { axe }, item_tables, &no_corpse, &merc_worn, &no_golem);
                    const auto none_back = d2d::d2s::parse_golem(gone, item_tables);
                    assert(none_back.has && !none_back.item && none_back.end == gone.size());
                }
                // A classic character's save, converted: both sections come with the first save.
                auto classic = hired; classic.status = 0; classic.merc_seed = 0;
                auto converted = d2d::d2s::write_save({}, classic, fresh_stats, { axe }, item_tables, &no_corpse, &no_corpse, &no_golem);
                assert(!d2d::d2s::parse_merc(converted, item_tables).has && !d2d::d2s::parse_golem(converted, item_tables).has);
                const bool turned = d2d::d2s::convert_to_expansion(converted);
                assert(turned);
                const auto first_save = d2d::d2s::write_save(converted, hired, fresh_stats, { std::move(axe) }, item_tables, &no_corpse, &merc_worn, &golem);
                assert(d2d::d2s::parse_merc_items(first_save, item_tables).size() == 1 && d2d::d2s::parse_golem(first_save, item_tables).item);
            }
            assert(merc_gear > 0);
            std::printf("items: %zu saves parsed, %d merc items\n", saves.size(), merc_gear);
        }
    }

    std::printf("OK\n");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "%s\n", error.what());
    return 1;
}
