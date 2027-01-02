// SPDX-License-Identifier: GPL-3.0-or-later
// D2Decomp .d2s writer: the parser (d2s.hpp, d2s_items.hpp) run backwards.
//
// A save is written over its original file (the template): the header's
// fields the game tracks go back at their offsets, everything else in the
// first 0x2FD bytes (hotkeys' neighbours, the NPC intro flags, ...) stays;
// then the stats ("gf"), the skills ("if") and the player's items ("JM")
// are encoded; the rest of the file (the corpse, the merc's and the golem's
// items) is copied as it was. Last, the file size (+0x08) and the checksum
// (+0x0C: every byte, with the checksum field zeroed, added to the running
// sum rotated left by one).
// A character with no template (made in d2d) gets a fresh header and
// empty corpse / merc / golem lists.
// test_d2s writes every real save it parses back and wants the same bytes.
#pragma once

#include "d2s.hpp"
#include "d2s_items.hpp"

#include <algorithm>
#include <array>
#include <cstddef>
#include <cstdint>
#include <cstring>
#include <optional>
#include <span>
#include <stdexcept>
#include <string>
#include <vector>

namespace d2d::d2s {

namespace detail {
struct BitWriter {
    std::vector<std::byte> out;
    std::size_t pos = 0;   // in bits
    void write(std::uint32_t value, int count) {
        for (int i = 0; i < count; ++i, ++pos) {
            if ((pos >> 3) >= out.size()) out.push_back(std::byte{ 0 });
            if (value >> i & 1) out[pos >> 3] |= std::byte(1 << (pos & 7));
        }
    }
    // FUN_00410eb0's: the value an int shifted down arithmetically, so past 32 bits its sign repeats.
    void write_signed(std::int32_t value, int count) {
        for (int i = 0; i < count; ++i) write(std::uint32_t(value >> std::min(i, 31)) & 1, 1);
    }
    // A field its value doesn't fit takes all ones (FUN_0062fff0's test is unsigned, so a negative value too).
    // 0x62af50: the field held to its bits.
    void write_held(std::uint32_t value, int count) {
        write(count < 32 ? std::min(value, (1u << count) - 1) : value, count);
    }
    void align() {
        pos = (pos + 7) & ~std::size_t(7);
        out.resize(pos >> 3);
    }
};

// The realm data after a save's item (d2s_items.hpp detail::realm): the third word is always 0.
// 0x629e40: the two words read.
inline void write_realm(BitWriter& writer, const Item& item, std::uint32_t file_version) {
    if (file_version <= 86) return;
    writer.write(!item.realm.empty(), 1);
    if (!item.realm.empty())
        for (std::size_t word = 0; word < (file_version > 93 ? 3u : 2u); ++word) writer.write(word < std::min<std::size_t>(item.realm.size(), 2) ? item.realm[word] : 0, 32);
}

// One entry of a unit's stat list, as FUN_00625c90 copies it out.
struct StatEntry { int stat = 0, param = 0; std::int32_t value = 0; };

// A save's stats after "gf" (FUN_00569540): each entry, in the list's order,
// whose ItemStatCost row has a CSvBits width (+0xa): its 9-bit id, the param
// in CSvParam (+0xb) bits when that's set, the value in CSvBits bits, held
// under 32 bits to 0 .. 2^w - 1, or -2^(w-1) .. 2^(w-1) - 1 with CSvSigned
// (+5 & 0x20; FUN_00637a00's column table); then 0x1ff.
inline void write_stat_list(BitWriter& writer, const ItemTables& item_tables, std::span<const StatEntry> entries) {
    for (const auto& entry : entries) {
        if (entry.stat < 0 || std::size_t(entry.stat) >= item_tables.stats.size()) continue;
        const auto& row = item_tables.stats[std::size_t(entry.stat)];
        const int width = row.csv_bits;
        if (width == 0) continue;
        std::int64_t value = entry.value;
        if (width < 32) {
            const std::int64_t low = row.csv_signed ? -(std::int64_t{ 1 } << (width - 1)) : 0;
            const std::int64_t high = row.csv_signed ? (std::int64_t{ 1 } << (width - 1)) - 1 : (std::int64_t{ 1 } << width) - 1;
            value = std::clamp(value, low, high);
        }
        writer.write(std::uint32_t(entry.stat), 9);
        if (row.csv_param != 0) writer.write(std::uint32_t(entry.param & 0xffff), row.csv_param);
        writer.write_signed(std::int32_t(value), width);
    }
    writer.write(0x1ff, 9);
}

// One property list (FUN_0062fff0 from 0x630e3b): each stat with Save Bits (poison_count, 326, has none) in
// stat order, those of value 0 left out. A run (17/18, the elemental min / max / length) goes under its first id,
// a partner the list doesn't have as 0; a partner's own entry is then written only when the run didn't say it.
// `file_version`: the save's; below 0x5d the 1.09 widths, as the reader takes them (detail::width).
// tools/emu/item_write.py runs FUN_0062fff0 on the same items.
inline void write_props(BitWriter& writer, const ItemTables& item_tables, const ItemProp* all_props, std::size_t all_count, std::uint32_t file_version = kMaxVersion) {
    std::vector<ItemProp> saved;
    for (std::size_t i = 0; i < all_count; ++i)
        if (all_props[i].stat >= 0 && std::size_t(all_props[i].stat) < item_tables.stats.size() && item_tables.stats[std::size_t(all_props[i].stat)].save_bits)
            saved.push_back(all_props[i]);
    std::ranges::stable_sort(saved, {}, &ItemProp::stat);
    // One entry a stat and param, as a stat list holds (two poison
    // affixes add up, FUN_00627260).
    std::vector<ItemProp> merged;
    for (const auto& prop : saved)
        if (!merged.empty() && merged.back().stat == prop.stat && merged.back().param == prop.param) merged.back().value += prop.value;
        else merged.push_back(prop);
    const auto put = [&](int stat, int value) {
        if (std::size_t(stat) >= item_tables.stats.size()) return;
        const auto width = detail::width(item_tables.stats[std::size_t(stat)], file_version);
        writer.write_held(std::uint32_t(value + width.add), width.bits);
    };
    std::array<int, kPoisonLength + 1> said{};                // what a run wrote for a partner
    for (const auto& prop : merged) {
        const bool in_run = std::size_t(prop.stat) < said.size();
        if (prop.value == 0 || (in_run && said[std::size_t(prop.stat)] == prop.value)) continue;
        const int partners = prop.stat == kMaxDamagePercent || prop.stat == kFireMinDamage || prop.stat == kLightningMinDamage || prop.stat == kMagicMinDamage ? 1
                             : prop.stat == kColdMinDamage || prop.stat == kPoisonMinDamage                                                             ? 2
                                                                                                                                                        : 0;
        writer.write(std::uint32_t(prop.stat), 9);
        if (partners == 0) {
            const auto width = detail::width(item_tables.stats[std::size_t(prop.stat)], file_version);
            if (width.param) writer.write_held(std::uint32_t(prop.param & 0xffff), width.param);
        }
        put(prop.stat, prop.value);
        for (int partner = prop.stat + 1; partner <= prop.stat + partners; ++partner) {
            const auto found = std::ranges::find_if(merged, [&](const ItemProp& other) { return other.stat == partner && other.param == 0; });
            const int value = found == merged.end() ? 0 : found->value;
            put(partner, value);
            said[std::size_t(partner)] = value;
        }
    }
    writer.write(0x1ff, 9);
}

// `file_version`: the save's (header +4), which decides the realm data's words.
// FUN_006312b0 -> FUN_0062fff0 for a save; its packet form (is_save 0) has no caller here.
inline void write_item(BitWriter& writer, const Item& original, const ItemTables& item_tables, std::uint32_t file_version = 0x60) {
    writer.write(0x4d4a, 16);
    Item item = original;
    const bool ear = item.code == "ear";
    if (ear || item_tables.compact.contains(item.code)) item.simple = true;   // ears, potions, scrolls, gems, runes: always short
    std::uint32_t flags = item.flags;
    auto flag = [&](int bit, bool set) { flags = set ? flags | 1u << bit : flags & ~(1u << bit); };
    flag(4, item.identified); flag(11, item.socketed); flag(16, ear); flag(21, item.simple);
    flag(22, item.ethereal); flag(24, item.personalized); flag(26, item.runeword);
    flags |= 1u << 23;                                        // set on every item in the real saves
    writer.write(flags, 32);
    writer.write_held(std::uint32_t(item.version), 10);
    writer.write_held(std::uint32_t(item.location), 3); writer.write_held(std::uint32_t(item.slot), 4);
    writer.write_held(std::uint32_t(item.column), 4); writer.write_held(std::uint32_t(item.row), 4); writer.write_held(std::uint32_t(item.panel), 3);
    if (ear) {
        writer.write(std::uint32_t(item.ear_class), 3); writer.write(std::uint32_t(item.ear_level), 7);
        for (const char letter : item.owner) writer.write(std::uint8_t(letter), 7);
        writer.write(0, 7);
    } else {
        for (std::size_t i = 0; i < 4; ++i) writer.write(i < item.code.size() ? std::uint8_t(item.code[i]) : std::uint8_t(' '), 8);
    }
    if (item.simple) {                                        // FUN_0062af80: common compact tail (ears included)
        if (file_version > 92 && item_tables.quest_difficulty.contains(item.code) && item_tables.stats.size() > kQuestItemDifficulty) {
            const auto& stat = item_tables.stats[kQuestItemDifficulty];
            writer.write(std::uint32_t(std::max(quest_difficulty_of(item), 0) + stat.save_add), stat.save_bits);
        }
        write_realm(writer, item, file_version);
    } else {
        writer.write_held(std::uint32_t(item.socketed_items.size()), 3);   // FUN_0062a900
        writer.write(item.uid, 32); writer.write(std::uint32_t(std::clamp(item.ilvl, 1, 99)), 7); writer.write_held(std::uint32_t(item.quality), 4);
        const bool pictured = item.picture >= 0 || item_tables.pictured.contains(item.code);
        writer.write(pictured, 1); if (pictured) writer.write_held(std::uint32_t(std::max(item.picture, 0)), 3);
        writer.write(item.class_affix > 0, 1); if (item.class_affix > 0) writer.write_held(std::uint32_t(item.class_affix), 11);
        // An unknown quality goes in as it is, the rest as normal's, its lists empty (FUN_0062fff0's default).
        const bool known = item.quality >= 1 && item.quality <= 9;
        if (!known) { item.props.clear(); item.main_props = 0; }
        switch (known ? item.quality : 2) {
            case 1: case 3: writer.write_held(std::uint32_t(item.qsub), 3); break;
            case 4: writer.write_held(std::uint32_t(item.prefix), 11); writer.write_held(std::uint32_t(item.suffix), 11); break;
            case 5: writer.write_held(std::uint32_t(item.set_id), 12); break;
            case 7: writer.write_held(std::uint32_t(item.unique_id), 12); break;
            case 6: case 8:
                writer.write_held(std::uint32_t(item.rare1), 8); writer.write_held(std::uint32_t(item.rare2), 8);
                for (const int affix : item.affixes) { writer.write(affix != 0, 1); if (affix) writer.write_held(std::uint32_t(affix), 11); }
                break;
            case 9: writer.write_held(std::uint32_t(item.rare1), 8); writer.write_held(std::uint32_t(item.rare2), 8); break;
            case 2:
                if (item_tables.charms.contains(item.code)) {
                    writer.write(item.charm_prefix, 1);
                    writer.write_held(std::uint32_t(item.charm_prefix ? item.prefix : item.suffix), 11);
                    }
                    if (item_tables.body_parts.contains(item.code)) writer.write_held(std::uint32_t(item.qsub), 10);
                    if (item_tables.books.contains(item.code)) writer.write_held(std::uint32_t(std::max(item.tome, 0)), 5);
                    break;
                default: break;
            }
            if (item.runeword) { writer.write_held(std::uint32_t(item.runeword_id), 12); writer.write_held(std::uint32_t(item.rw_extra), 4); }
            if (item.personalized) { for (const char letter : item.owner) writer.write(std::uint8_t(letter), 7); writer.write(0, 7); }
            write_realm(writer, item, file_version);
            // The widths the parser reads them with (detail::field_width).
            if (item_tables.armor.contains(item.code)) {
                const auto width = detail::field_width(item_tables, kArmorClass, file_version);
                writer.write_held(std::uint32_t(item.defense + width.add), width.bits);
            }
            if (item_tables.armor.contains(item.code) || item_tables.weapons.contains(item.code)) {
                const auto max_width = detail::field_width(item_tables, kMaxDurability, file_version);
                writer.write_held(std::uint32_t(item.max_durability + max_width.add), max_width.bits);
                if (item.max_durability) {
                    const auto width = detail::field_width(item_tables, kDurability, file_version);
                    writer.write_held(std::uint32_t(item.durability + width.add), width.bits);
                }
            }
            if (item_tables.stackable.contains(item.code)) writer.write_held(std::uint32_t(std::max(item.quantity, 0)), 9);
            if (item.socketed) writer.write_held(std::uint32_t(item.sockets), detail::field_width(item_tables, detail::kNumSocketsRow, file_version).bits);
            if (item.quality == 5) writer.write(std::uint32_t(item.set_lists), 5);
            // Items made in d2d have no runeword list: all of props is the main one.
            const std::size_t main = item.runeword ? std::min(item.main_props, item.props.size()) : item.props.size();
            write_props(writer, item_tables, item.props.data(), main, file_version);
            std::size_t offset = 0;
            for (const auto count : item.set_list_sizes) { write_props(writer, item_tables, item.set_props.data() + offset, count, file_version); offset += count; }
            if (item.runeword) write_props(writer, item_tables, item.props.data() + main, item.props.size() - main, file_version);
    }
    writer.align();
    for (const auto& socketed : item.socketed_items) write_item(writer, socketed, item_tables, file_version);
}
}  // namespace detail

// The checksum at +0x0C: over the whole file with that field zeroed, each
// byte added to the sum rotated left by one bit (FUN_00411130, whose callers
// zero the field first; verified by tools/emu/bit_buffer.py).
inline std::uint32_t save_checksum(std::span<const std::byte> bytes) {
    std::uint32_t sum = 0;
    for (std::size_t i = 0; i < bytes.size(); ++i) {
        const std::uint32_t value = i >= 0x0C && i < 0x10 ? 0 : std::uint32_t(std::uint8_t(bytes[i]));
        sum = (sum << 1 | sum >> 31) + value;
    }
    return sum;
}

// Convert to Expansion (char-select's YES, FUN_0043b520 -> FUN_0043caa0): a
// save with the magic, version 0x5c on and at least 0x14f bytes gets status
// bit 0x20 (+0x24), its checksum zeroed and summed again, and is written
// back. game.exe reads and writes at most 0x2000 bytes (bugs.md); this
// takes the whole file. False: too old or short, left as it was.
inline bool convert_to_expansion(std::vector<std::byte>& bytes) {
    constexpr std::size_t kLeast = 0x14f, kStatus = 0x24, kChecksum = 0x0C;
    constexpr std::uint32_t kFirstVersion = 0x5c;
    std::uint32_t magic = 0, version = 0;
    if (bytes.size() < kLeast) return false;
    std::memcpy(&magic, bytes.data(), 4);
    std::memcpy(&version, bytes.data() + 4, 4);
    if (magic != kMagic || version < kFirstVersion) return false;
    bytes[kStatus] |= std::byte{ 0x20 };
    std::memset(bytes.data() + kChecksum, 0, 4);
    const std::uint32_t sum = save_checksum(bytes);
    std::memcpy(bytes.data() + kChecksum, &sum, 4);
    return true;
}

// The whole file, as FUN_00569ad0 writes it (tools/emu/d2s_whole_file.py),
// but for a corpse's 12 bytes, zeros here, and a file past 0x2000 bytes, which
// ends game.exe (d2s-save-write.md). `original`: the save as read (empty for a character made
// in d2d); its unknown header bytes and trailing lists are kept.
// `corpse`: the corpse's items to write in the corpse list (an empty vector:
// none), or nullptr to keep the original's. `merc`: what the merc wears, for
// an expansion character's merc list (FUN_005699a0: "jf", then "JM" and the
// items while it has a merc, header.merc_seed), or nullptr to keep the
// original's. `golem`: the item in the Iron Golem that stands, for an
// expansion character's "kf" (FUN_00569a00), or nullptr to keep the
// original's.
inline std::vector<std::byte> write_save(std::span<const std::byte> original, const Header& header, const Stats& stats,
                                         const std::vector<Item>& items, const ItemTables& item_tables,
                                         const std::vector<Item>* corpse = nullptr, const std::vector<Item>* merc = nullptr,
                                         const std::optional<Item>* golem = nullptr) {
    constexpr std::size_t kGf = 0x2FD;
    std::vector<std::byte> bytes(kGf, std::byte{ 0 });
    const bool has_template = original.size() >= kGf;
    if (has_template) std::memcpy(bytes.data(), original.data(), kGf);
    auto w32 = [&](std::size_t off, std::uint32_t value) { std::memcpy(bytes.data() + off, &value, 4); };
    auto w16 = [&](std::size_t off, std::uint16_t value) { std::memcpy(bytes.data() + off, &value, 2); };
    w32(0x00, kMagic);
    const std::uint32_t version = header.version ? header.version : kMaxVersion;
    w32(0x04, version);
    std::memset(bytes.data() + 0x14, 0, 16);
    std::memcpy(bytes.data() + 0x14, header.name.data(), std::min<std::size_t>(header.name.size(), 15));
    bytes[0x24] = std::byte(header.status); bytes[0x25] = std::byte(header.progression);
    bytes[0x28] = std::byte(header.cls);    bytes[0x2B] = std::byte(header.level);
    // The stat and skill counts (16, 30): the loader steps over "if" by
    // +0x2A bytes (FUN_0056a710), +0x29 is the stat count of saves before
    // 0x5f (FUN_0056a620). A 0 skips nothing: the host's item list starts
    // on "if" and the join is refused (B4 7, FUN_0056a7e0's 0x14). d2d's
    // own saves before this had 0 there: written every time, they mend.
    bytes[0x29] = std::byte{ 0x10 }; bytes[0x2A] = std::byte{ 0x1E };
    w32(0x10, header.weapon_set);
    w32(0x30, header.last_played);
    w32(0x34, 0xffffffff);                                   // as FUN_00568f20 writes it
    for (std::size_t i = 0; i < 16; ++i) w32(0x38 + i * 4, header.hotkeys[i]);
    // FUN_00568f20: the switch's kept pairs, +0x84 (FUN_00623220) at 0x80 and +0x80 (FUN_00623290) at 0x84
    w32(0x78, header.left_skill); w32(0x7C, header.right_skill); w32(0x80, header.left_swap); w32(0x84, header.right_swap);
    std::memcpy(bytes.data() + 0x88, header.appearance.data(), 16);
    std::memcpy(bytes.data() + 0x98, header.tints.data(), 16);
    std::memcpy(bytes.data() + 0xA8, header.difficulty.data(), 3);
    w32(0xAB, header.map_id);
    // 0x568e60
    w16(0xB1, header.merc_dead ? 1 : 0); w32(0xB3, header.merc_seed); w16(0xB7, header.merc_name); w16(0xB9, header.merc_type); w32(0xBB, header.merc_exp);
    // Quests (FUN_00569320): "Woo!", 6, 0x12a, then each difficulty's 96 flag bytes.
    std::memcpy(bytes.data() + 0x14F, "Woo!", 4); w32(0x153, 6); w16(0x157, 298);
    // 0x65c560
    for (std::size_t difficulty = 0; difficulty < 3; ++difficulty) std::memcpy(bytes.data() + 0x159 + difficulty * 96, header.quests[difficulty].data(), 96);
    // Waypoints (FUN_005693e0): "WS", 1, 0x50, then per difficulty a 24-byte
    // slot: the 16-byte record, whose first word FUN_006610b0 makes 0x102,
    // and 8 zero bytes. d2d holds the record's first 5 flag bytes; its other
    // 9 are the template's, as game.exe writes back what it read.
    std::memcpy(bytes.data() + 0x279, "WS", 2); w32(0x27B, 1); w16(0x27F, 0x50);
    for (std::size_t difficulty = 0; difficulty < 3; ++difficulty) {
        const std::size_t slot = 0x281 + difficulty * 24;
        w16(slot, 0x102);
        std::memcpy(bytes.data() + slot + 2, header.waypoints[difficulty].data(), 5);
        std::memset(bytes.data() + slot + 16, 0, 8);
    }
    if (!has_template) { bytes[0x2C9] = std::byte{ 0x01 }; std::memcpy(bytes.data() + 0x2CA, "w4", 2); }   // 01 77 34 00: 0x34 the size
    for (std::size_t difficulty = 0; difficulty < 3; ++difficulty) {
        std::memcpy(bytes.data() + 0x2CD + difficulty * 8, &header.intros[difficulty], 8);
        std::memcpy(bytes.data() + 0x2E5 + difficulty * 8, &header.congrats[difficulty], 8);
    }

    // Stats: the unit's list holds those that aren't zero, by id, the level
    // always; FUN_00569540 writes them (write_stat_list). Experience (32 bits)
    // goes as its i32's bits.
    detail::BitWriter writer;
    writer.write('g', 8); writer.write('f', 8);
    std::vector<detail::StatEntry> listed;
    for (int id = 0; id < 16; ++id)
        if (stats.values[std::size_t(id)] != 0 || id == kLevel) listed.push_back({ id, 0, std::int32_t(std::uint32_t(stats.values[std::size_t(id)])) });
    detail::write_stat_list(writer, item_tables, listed);
    writer.align();
    bytes.insert(bytes.end(), writer.out.begin(), writer.out.end());
    // Skills (FUN_005696f0): "if", then each of the class's skills' base
    // level (FUN_006442a0 with 0: skill +0x28, no item bonus), held to
    // 0 .. FUN_00611830(0), Experience.txt MaxLvl's Amazon.
    bytes.push_back(std::byte{ 'i' }); bytes.push_back(std::byte{ 'f' });
    for (const auto skill_level : stats.skills) bytes.push_back(std::byte(std::min<int>(skill_level, item_tables.max_level)));

    // The player's items (FUN_005697b0 -> FUN_00531bb0; its trade-backup
    // branch, FUN_005675e0, has no counterpart: d2d has no trade).
    bytes.push_back(std::byte{ 'J' }); bytes.push_back(std::byte{ 'M' });
    bytes.push_back(std::byte(items.size() & 0xff)); bytes.push_back(std::byte(items.size() >> 8));
    detail::BitWriter item_writer;
    for (const auto& item : items) detail::write_item(item_writer, item, item_tables, version);
    bytes.insert(bytes.end(), item_writer.out.begin(), item_writer.out.end());

    // The rest as it was: where the original's player list ended.
    std::size_t tail = original.size();
    if (has_template) {
        try {
            const auto ost = parse_stats(original, item_tables);
            const int count = int(std::uint8_t(original[ost.items_at + 2])) | int(std::uint8_t(original[ost.items_at + 3])) << 8;
            detail::Bits bits{ original, (ost.items_at + 4) * 8, detail::save_version(original) };
            for (int i = 0; i < count; ++i) detail::item(bits, item_tables);
            tail = bits.pos / 8;
        } catch (const std::runtime_error&) { tail = original.size(); }   // a header-only template: nothing after it
    }
    auto corpse_list = [&] {                                 // "JM" <count>, then 12 bytes and its items
        bytes.push_back(std::byte{ 'J' }); bytes.push_back(std::byte{ 'M' });
        bytes.push_back(std::byte(corpse->empty() ? 0 : 1)); bytes.push_back(std::byte{ 0 });
        if (corpse->empty()) return;
        for (int i = 0; i < 12; ++i) bytes.push_back(std::byte{ 0 });
        bytes.push_back(std::byte{ 'J' }); bytes.push_back(std::byte{ 'M' });
        bytes.push_back(std::byte(corpse->size() & 0xff)); bytes.push_back(std::byte(corpse->size() >> 8));
        detail::BitWriter corpse_writer;
        for (const auto& item : *corpse) detail::write_item(corpse_writer, item, item_tables, version);
        bytes.insert(bytes.end(), corpse_writer.out.begin(), corpse_writer.out.end());
    };
    auto merc_list = [&] {                                   // "jf", then the merc's "JM" <count> and items
        bytes.push_back(std::byte{ 'j' }); bytes.push_back(std::byte{ 'f' });
        if (!header.merc_seed) return;
        const std::size_t count = merc ? merc->size() : 0;
        bytes.push_back(std::byte{ 'J' }); bytes.push_back(std::byte{ 'M' });
        bytes.push_back(std::byte(count & 0xff)); bytes.push_back(std::byte(count >> 8));
        detail::BitWriter merc_writer;
        if (merc) for (const auto& item : *merc) detail::write_item(merc_writer, item, item_tables, version);
        bytes.insert(bytes.end(), merc_writer.out.begin(), merc_writer.out.end());
    };
    auto golem_section = [&] {                               // "kf", 1 and the item, or 0
        bytes.push_back(std::byte{ 'k' }); bytes.push_back(std::byte{ 'f' });
        const bool stands = golem && *golem;
        bytes.push_back(std::byte(stands ? 1 : 0));
        if (!stands) return;
        detail::BitWriter golem_writer;
        detail::write_item(golem_writer, **golem, item_tables, version);
        bytes.insert(bytes.end(), golem_writer.out.begin(), golem_writer.out.end());
    };
    if (tail < original.size()) {                            // the corpse and merc lists anew, the rest as it was
        std::size_t after = tail;
        if (corpse) {
            try { after = parse_corpse(original, item_tables).end; } catch (const std::runtime_error&) {}
            corpse_list();
        }
        if (merc && header.expansion()) {
            // A save made in d2d before this had no merc list after "jf"
            // with a merc hired: game.exe then failed to load it (#139).
            // One that ends with the corpse list was a classic character's,
            // now converted: it gets both sections.
            try {
                if (const auto parsed_merc = parse_merc(original, item_tables); parsed_merc.has || parsed_merc.begin == original.size()) {
                    if (!corpse) bytes.insert(bytes.end(), original.begin() + std::ptrdiff_t(after), original.begin() + std::ptrdiff_t(parsed_merc.begin));
                    after = parsed_merc.end;
                    merc_list();
                }
            } catch (const std::runtime_error&) {}
        }
        if (golem && header.expansion()) {
            // One whose item doesn't parse was never made into a golem: it stays as it was, till another golem stands.
            try {
                const std::size_t begin = parse_merc(original, item_tables).end;
                std::optional<GolemItem> parsed_golem;
                try { parsed_golem = parse_golem(original, item_tables); } catch (const std::runtime_error&) {}
                if (parsed_golem ? parsed_golem->has || begin == original.size() : golem->has_value()) {
                    bytes.insert(bytes.end(), original.begin() + std::ptrdiff_t(after), original.begin() + std::ptrdiff_t(begin));
                    after = parsed_golem ? parsed_golem->end : original.size();
                    golem_section();
                }
            } catch (const std::runtime_error&) {}
        }
        bytes.insert(bytes.end(), original.begin() + std::ptrdiff_t(after), original.end());
    } else {
        if (corpse) corpse_list();
        else for (const char letter : { 'J', 'M', '\0', '\0' }) bytes.push_back(std::byte(letter));
        if (header.expansion()) {
            merc_list();
            golem_section();
        }
    }
    w32(0x08, std::uint32_t(bytes.size()));
    w32(0x0C, 0);
    w32(0x0C, save_checksum(bytes));
    return bytes;
}

}  // namespace d2d::d2s
