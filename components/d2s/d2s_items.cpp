// SPDX-License-Identifier: GPL-3.0-or-later
#include "d2s_items.hpp"

#include <txt.hpp>

#include <array>
#include <cstddef>
#include <cstdint>
#include <optional>
#include <span>
#include <stdexcept>
#include <string>
#include <unordered_map>
#include <unordered_set>
#include <utility>
#include <vector>

namespace d2d::d2s {

int quest_difficulty_of(const Item& item) {
    if (item.quest_difficulty >= 0) return item.quest_difficulty;
    for (const auto& prop : item.props) if (prop.stat == 356) return prop.value;
    return -1;
}

auto ItemTables::from(const txt::Table& isc, const txt::Table& armor_t,
                       const txt::Table& weapons_t, const txt::Table& misc_t,
                       const txt::Table* itemtypes) -> ItemTables {
    ItemTables item_tables;
    // ItemTypes rows by Code and each row's Equiv1 / Equiv2; a type "is
    // a" row when it is it or a parent is (at most 64 steps, as D2's walk).
    std::unordered_map<std::string, int> type_rows;
    std::vector<std::array<int, 2>> type_parents;
    if (itemtypes) {
        const auto c_code = itemtypes->col("Code"), c_equiv1 = itemtypes->col("Equiv1"), c_equiv2 = itemtypes->col("Equiv2");
        for (std::size_t type_row = 0; type_row < itemtypes->size(); ++type_row)
            if (const auto type_code = itemtypes->get(type_row, c_code); !type_code.empty()) type_rows.emplace(std::string(type_code), int(type_row));
        type_parents.resize(itemtypes->size());
        for (std::size_t type_row = 0; type_row < itemtypes->size(); ++type_row) {
            const auto equiv1 = type_rows.find(std::string(itemtypes->get(type_row, c_equiv1)));
            const auto equiv2 = type_rows.find(std::string(itemtypes->get(type_row, c_equiv2)));
            type_parents[type_row] = { equiv1 == type_rows.end() ? -1 : equiv1->second, equiv2 == type_rows.end() ? -1 : equiv2->second };
        }
    }
    const auto is_a = [&](std::string_view type_code, int ancestor) {
        const auto found = type_rows.find(std::string(type_code));
        if (found == type_rows.end()) return false;
        std::vector<int> pending{ found->second };
        for (std::size_t next = 0; next < pending.size() && next < 64; ++next) {
            if (pending[next] == ancestor) return true;
            for (const int parent : type_parents[std::size_t(pending[next])]) if (parent >= 0) pending.push_back(parent);
        }
        return false;
    };
    const auto c_id = isc.col("ID"), c_b = isc.col("Save Bits"),
               c_a = isc.col("Save Add"), c_p = isc.col("Save Param Bits"),
               c_c = isc.col("CSvBits"), c_old_bits = isc.col("1.09-Save Bits"), c_old_add = isc.col("1.09-Save Add"),
               c_csv_param = isc.col("CSvParam"), c_csv_signed = isc.col("CSvSigned");
    auto num = [](std::string_view text) { return text.empty() ? 0 : std::stoi(std::string(text)); };
    for (std::size_t row = 0; row < isc.size(); ++row) {
        const auto id = isc.get(row, c_id);
        if (id.empty()) continue;
        const auto stat_id = std::size_t(num(id));
        if (stat_id >= item_tables.stats.size()) item_tables.stats.resize(stat_id + 1);
        item_tables.stats[stat_id] = { num(isc.get(row, c_b)), num(isc.get(row, c_a)), num(isc.get(row, c_p)),
                       num(isc.get(row, c_c)), num(isc.get(row, c_old_bits)), num(isc.get(row, c_old_add)),
                       num(isc.get(row, c_csv_param)), num(isc.get(row, c_csv_signed)) != 0 };
    }
    auto codes = [&](const txt::Table& tab, auto& into) {
        for (std::size_t row = 0; row < tab.size(); ++row) {
            const std::string code(tab.get(row, "code"));
            into.insert(code);
            if (tab.get(row, "stackable") == "1") item_tables.stackable.insert(code);
            if (tab.get(row, "compactsave") == "1") item_tables.compact.insert(code);
            if (!tab.get(row, "quest").empty() && tab.get(row, "quest") != "0" && !tab.get(row, "questdiffcheck").empty()
                && tab.get(row, "questdiffcheck") != "0")
                item_tables.quest_difficulty.insert(code);
            const auto type = tab.get(row, "type"), type2 = tab.get(row, "type2");
            const auto item_is = [&](int ancestor) { return is_a(type, ancestor) || is_a(type2, ancestor); };
            if (const auto type_row = type_rows.find(std::string(type)); type_row != type_rows.end()
                && num(itemtypes->get(std::size_t(type_row->second), "VarInvGfx")) != 0) item_tables.pictured.insert(code);
            if (item_is(kCharmType)) item_tables.charms.insert(code);
            if (item_is(kBodyPartType) && !item_is(kPlayerBodyPartType)) item_tables.body_parts.insert(code);
            if (item_is(kScrollType) || item_is(kBookType)) item_tables.books.insert(code);
        }
    };
    std::unordered_set<std::string> misc;
    codes(armor_t, item_tables.armor); codes(weapons_t, item_tables.weapons); codes(misc_t, misc);
    return item_tables;
}

}  // namespace d2d::d2s

namespace d2d::d2s::detail {

std::uint32_t Bits::read(int count) {
    std::uint32_t value = 0;
    for (int i = 0; i < count; ++i, ++pos) {
        if ((pos >> 3) >= bytes.size()) throw std::runtime_error("d2s items: read past end");
        value |= std::uint32_t((std::uint8_t(bytes[pos >> 3]) >> (pos & 7)) & 1) << i;
    }
    return value;
}

Width width(const ItemTables::Stat& stat, std::uint32_t file_version) {
    if (file_version < 0x5d) return { stat.save_bits_109, stat.save_add_109, 0 };
    return { stat.save_bits, stat.save_add, stat.param_bits };
}

Width field_width(const ItemTables& item_tables, int row, std::uint32_t file_version) {
    const Width vanilla = row == kArmorClass ? Width{ file_version < 0x5d ? 10 : 11, 10 } : row == kMaxDurability ? Width{ 8, 0 } : row == kDurability ? Width{ 9, 0 } : Width{ 4, 0 };
    Width read = std::size_t(row) < item_tables.stats.size() ? width(item_tables.stats[std::size_t(row)], file_version) : Width{};
    if (!read.bits) read = vanilla;
    if (row == kDurability && file_version < 0x60) read.bits = 8;
    if (row == kNumSocketsRow) read.add = 0;
    return read;
}

int stat_109(int stat, std::uint32_t file_version) {
    if (file_version >= 0x5d) return stat;
    switch (stat) {
        case 0x5c: case 0x5e: return 0x5d;
        case 0x5f: case 0x61: return 0x60;
        case 0x62: case 100:  return 99;
        case 0x65: case 0x67: return 0x66;
        case 0x68: case 0x6a: return 0x69;
        default: return stat;
    }
}

void props(Bits& bits, const ItemTables& item_tables, std::vector<ItemProp>& out) {
    for (;;) {
        const int id = int(bits.read(9));
        if (id == 0x1ff) return;
        // Stats that carry the next ones with them.
        int run = 1;
        if (id == kMaxDamagePercent || id == kFireMinDamage || id == kLightningMinDamage || id == kMagicMinDamage) run = 2;
        if (id == kColdMinDamage || id == kPoisonMinDamage) run = 3;
        for (int stat = id; stat < id + run; ++stat) {
            if (std::size_t(stat) >= item_tables.stats.size() || item_tables.stats[std::size_t(stat)].save_bits == 0)
                throw std::runtime_error("d2s items: unknown stat " + std::to_string(stat));
            const auto read = width(item_tables.stats[std::size_t(stat)], bits.file_version);
            const int param = read.param ? int(bits.read(read.param)) : 0;
            out.push_back({ stat_109(stat, bits.file_version), param, int(bits.read(read.bits)) - read.add });
        }
    }
}

std::uint32_t save_version(std::span<const std::byte> save) {
    if (save.size() < 8) return 0x60;
    return std::uint32_t(std::uint8_t(save[4])) | std::uint32_t(std::uint8_t(save[5])) << 8
         | std::uint32_t(std::uint8_t(save[6])) << 16 | std::uint32_t(std::uint8_t(save[7])) << 24;
}

void realm(Bits& bits, Item& parsed) {
    if (bits.file_version > 86 && bits.read(1))
        for (std::uint32_t word = 0; word < (bits.file_version > 93 ? 3u : 2u); ++word) parsed.realm.push_back(bits.read(32));
}

Item item(Bits& bits, const ItemTables& item_tables, NetPlace* net, int depth) {
    if (!net && (bits.pos % 8 || bits.read(16) != 0x4d4a)) throw std::runtime_error("d2s items: missing JM");
    // 0x62ae20: the header read once more for its code and place.
    Item parsed;
    const std::uint32_t flags = bits.read(32);
    parsed.flags = flags;
    parsed.identified   = flags >> 4 & 1;  parsed.socketed = flags >> 11 & 1;
    const bool ear  = flags >> 16 & 1; parsed.simple   = flags >> 21 & 1;
    parsed.ethereal     = flags >> 22 & 1; parsed.personalized = flags >> 24 & 1;
    parsed.runeword     = flags >> 26 & 1;
    parsed.version = int(bits.read(10));          // item data +0x30 (FUN_0062a970 -> FUN_0062a6c0)
    parsed.location = int(bits.read(3));
    // FUN_0062cbe0 puts either pair on the item's static path: FUN_00620470 x, FUN_006204c0 y
    // (0x62cc7b / 0x62cc8a for the 16-bit pair, 0x62cc3e / 0x62cc4d for column and row).
    if (net && (parsed.location == 3 || parsed.location == 5)) {
        net->x = int(bits.read(16)); net->y = int(bits.read(16));
    } else {
        parsed.slot = int(bits.read(4));
        parsed.column = int(bits.read(4)); parsed.row = int(bits.read(4)); parsed.panel = int(bits.read(3));
    }
    int filled = 0;
    if (ear) {
        parsed.code = "ear";
        parsed.ear_class = int(bits.read(3)); parsed.ear_level = int(bits.read(7));
        while (const auto letter = bits.read(7)) parsed.owner.push_back(char(letter));
    } else {
        for (int i = 0; i < 4; ++i) {
            const char letter = char(bits.read(8));
            if (letter != ' ' && letter != '\0') parsed.code.push_back(letter);
        }
        if (parsed.simple && net && parsed.code == "gld") net->gold = int(bits.read(bits.read(1) ? 32 : 12));
    }
    // A compact item (FUN_0062a970, ears included) has no socket count:
    // after the ear fields or 4-byte code (+ net gold), a questdiffcheck
    // quest item carries its difficulty (save version > 92), then the
    // realm data (is_save and save version > 86).
    if (parsed.simple || ear) {
        if (bits.file_version > 92 && item_tables.quest_difficulty.contains(parsed.code) && item_tables.stats.size() > kQuestItemDifficulty) {
            const auto& stat = item_tables.stats[kQuestItemDifficulty];
            parsed.quest_difficulty = int(bits.read(stat.save_bits)) - stat.save_add;
        }
        if (!net) realm(bits, parsed);
    } else {
        filled = int(bits.read(3));
        if (!net) parsed.uid = bits.read(32);
        parsed.ilvl = int(bits.read(7)); parsed.quality = int(bits.read(4));
        if (bits.read(1)) parsed.picture = int(bits.read(3));
        if (bits.read(1)) parsed.class_affix = int(bits.read(11));   // class-specific auto affix
        const bool named = !net || parsed.identified;                 // else the host leaves the names out (FUN_0062cbe0 cases 4..9)
        switch (parsed.quality >= 1 && parsed.quality <= 9 ? parsed.quality : 2) {
            case 1: case 3: parsed.qsub = int(bits.read(3)); break;
            case 4: if (named) { parsed.prefix = int(bits.read(11)); parsed.suffix = int(bits.read(11)); } break;
            case 5: if (named) parsed.set_id = int(bits.read(12)); break;
            case 7: if (named) parsed.unique_id = int(bits.read(12)); break;
            case 6: case 8:
                if (named) { parsed.rare1 = int(bits.read(8)); parsed.rare2 = int(bits.read(8)); }
                for (auto& affix : parsed.affixes) affix = bits.read(1) ? int(bits.read(11)) : 0;
                break;
            case 9: if (named) { parsed.rare1 = int(bits.read(8)); parsed.rare2 = int(bits.read(8)); } break;
            case 2:   // a charm (identified, or a save's): 1 bit, then 11; a body part not a player's: 10; a book or scroll: 5
                if (item_tables.charms.contains(parsed.code) && named) {
                    parsed.charm_prefix = bits.read(1) != 0;
                    (parsed.charm_prefix ? parsed.prefix : parsed.suffix) = int(bits.read(11));
                    }
                    if (item_tables.body_parts.contains(parsed.code)) parsed.qsub = int(bits.read(10));
                    if (item_tables.books.contains(parsed.code)) parsed.tome = int(bits.read(5));
                    break;
                default: break;
            }
            if (parsed.runeword) { parsed.runeword_id = int(bits.read(12)); parsed.rw_extra = int(bits.read(4)); }
            if (parsed.personalized) while (const auto letter = bits.read(7)) parsed.owner.push_back(char(letter));
            if (!net) realm(bits, parsed);
            // Defence, max durability, durability, socket count: the rows' widths (field_width).
            if (item_tables.armor.contains(parsed.code)) {
                const auto read = field_width(item_tables, kArmorClass, bits.file_version);
                parsed.defense = int(bits.read(read.bits)) - read.add;
            }
            if (item_tables.armor.contains(parsed.code) || item_tables.weapons.contains(parsed.code)) {
                const auto max_read = field_width(item_tables, kMaxDurability, bits.file_version);
                if ((parsed.max_durability = int(bits.read(max_read.bits)) - max_read.add)) {   // max, then current when max isn't 0
                    const auto read = field_width(item_tables, kDurability, bits.file_version);
                    parsed.durability = int(bits.read(read.bits)) - read.add;
                }
            }
            if (item_tables.stackable.contains(parsed.code)) parsed.quantity = int(bits.read(9));
            if (parsed.socketed) parsed.sockets = int(bits.read(field_width(item_tables, kNumSocketsRow, bits.file_version).bits));
            if (net && !parsed.identified) return parsed;            // no stat lists
            int lists = 0;
            if (parsed.quality == 5) { parsed.set_lists = int(bits.read(5)); for (auto set_list = parsed.set_lists; set_list; set_list &= set_list - 1) ++lists; }
            props(bits, item_tables, parsed.props);
            parsed.main_props = parsed.props.size();
            for (int i = 0; i < lists; ++i) {
                const auto props_before = parsed.set_props.size();
                props(bits, item_tables, parsed.set_props);
                parsed.set_list_sizes.push_back(parsed.set_props.size() - props_before);
            }
            if (parsed.runeword) props(bits, item_tables, parsed.props);
    }
    if (net) return parsed;                                         // its sockets' items come apart
    bits.pos = (bits.pos + 7) & ~std::size_t(7);
    if (filled > 0 && depth > 0) throw std::runtime_error("d2s items: a socketed item with items in it");   // a joiner's save: no chain to run the stack out
    for (int i = 0; i < filled; ++i) parsed.socketed_items.push_back(item(bits, item_tables, nullptr, depth + 1));
    return parsed;
}

}  // namespace d2d::d2s::detail

namespace d2d::d2s {

std::optional<NetItem> parse_net_item(std::span<const std::byte> bits_bytes, const ItemTables& item_tables) {
    detail::Bits bits{ bits_bytes, 0 };
    detail::NetPlace place;
    try {
        auto parsed = detail::item(bits, item_tables, &place);
        if (bits.pos > bits_bytes.size() * 8) return std::nullopt;
        return NetItem{ std::move(parsed), place.x, place.y, place.gold };
    } catch (const std::runtime_error&) {
        return std::nullopt;
    }
}

Stats parse_stats(std::span<const std::byte> save, const ItemTables& item_tables) {
    constexpr std::size_t kGf = 0x2FD;
    if (save.size() < kGf + 2 || save[kGf] != std::byte{'g'} || save[kGf + 1] != std::byte{'f'})
        throw std::runtime_error("d2s: no stats section");
    Stats stats;
    detail::Bits bits{ save, (kGf + 2) * 8 };
    for (;;) {   // 0x56a4f0
        const int id = int(bits.read(9));
        if (id == 0x1ff) break;
        if (std::size_t(id) >= item_tables.stats.size() || item_tables.stats[std::size_t(id)].csv_bits == 0)
            throw std::runtime_error("d2s: unknown character stat " + std::to_string(id));
        const auto val = bits.read(item_tables.stats[std::size_t(id)].csv_bits);
        if (id < 16) stats.values[std::size_t(id)] = val;
    }
    const std::size_t items_at = (bits.pos + 7) / 8;              // "if" + 30 bytes follow
    if (items_at + 32 > save.size() || save[items_at] != std::byte{'i'} || save[items_at + 1] != std::byte{'f'})
        throw std::runtime_error("d2s: skills section not after stats");
    for (std::size_t i = 0; i < 30; ++i) stats.skills[i] = std::uint8_t(save[items_at + 2 + i]);
    stats.items_at = items_at + 32;
    return stats;
}

std::vector<Item> parse_items(std::span<const std::byte> save, const ItemTables& item_tables) {
    // Exactly after the stats + skills sections; the fixed-width scan is
    // only a fallback for tables without CSvBits (unit tests).
    std::size_t offset = 0x2FD;
    try { offset = parse_stats(save, item_tables).items_at; } catch (const std::runtime_error&) {
        for (; offset + 4 <= save.size(); ++offset)
            if (save[offset] == std::byte{'J'} && save[offset + 1] == std::byte{'M'}) break;
    }
    if (offset + 4 > save.size()) throw std::runtime_error("d2s items: no item list");
    const int count = int(std::uint8_t(save[offset + 2])) | int(std::uint8_t(save[offset + 3])) << 8;
    detail::Bits bits{ save, (offset + 4) * 8, detail::save_version(save) };
    std::vector<Item> out;
    for (int i = 0; i < count; ++i) out.push_back(detail::item(bits, item_tables));
    return out;
}

CorpseList parse_corpse(std::span<const std::byte> save, const ItemTables& item_tables) {
    CorpseList corpse;
    const auto items_at = parse_stats(save, item_tables).items_at;
    const int count = int(std::uint8_t(save[items_at + 2])) | int(std::uint8_t(save[items_at + 3])) << 8;
    detail::Bits bits{ save, (items_at + 4) * 8, detail::save_version(save) };
    for (int i = 0; i < count; ++i) detail::item(bits, item_tables);
    corpse.begin = corpse.end = bits.pos / 8;
    if (corpse.begin + 4 > save.size() || save[corpse.begin] != std::byte{'J'} || save[corpse.begin + 1] != std::byte{'M'}) return corpse;
    const int corpses = int(std::uint8_t(save[corpse.begin + 2])) | int(std::uint8_t(save[corpse.begin + 3])) << 8;
    std::size_t corpse_offset = corpse.begin + 4;
    for (int k = 0; k < corpses; ++k) {
        corpse_offset += 12;
        if (corpse_offset + 4 > save.size() || save[corpse_offset] != std::byte{'J'}) throw std::runtime_error("d2s: corpse without items");
        const int item_count = int(std::uint8_t(save[corpse_offset + 2])) | int(std::uint8_t(save[corpse_offset + 3])) << 8;
        detail::Bits corpse_bits{ save, (corpse_offset + 4) * 8, detail::save_version(save) };
        for (int i = 0; i < item_count; ++i) corpse.items.push_back(detail::item(corpse_bits, item_tables));
        corpse_offset = corpse_bits.pos / 8;
        corpse.has = true;
    }
    corpse.end = corpse_offset;
    return corpse;
}

MercList parse_merc(std::span<const std::byte> save, const ItemTables& item_tables) {
    MercList merc;
    const std::size_t start = parse_corpse(save, item_tables).end;
    merc.begin = merc.end = start;
    if (start + 2 > save.size() || save[start] != std::byte{'j'} || save[start + 1] != std::byte{'f'}) return merc;
    merc.has = true;
    merc.end = start + 2;
    if (start + 6 > save.size() || save[start + 2] != std::byte{'J'} || save[start + 3] != std::byte{'M'}) return merc;
    const int count = int(std::uint8_t(save[start + 4])) | int(std::uint8_t(save[start + 5])) << 8;
    detail::Bits bits{ save, (start + 6) * 8, detail::save_version(save) };
    for (int i = 0; i < count; ++i) merc.items.push_back(detail::item(bits, item_tables));
    merc.end = bits.pos / 8;
    return merc;
}

GolemItem parse_golem(std::span<const std::byte> save, const ItemTables& item_tables) {
    GolemItem golem;
    const auto merc = parse_merc(save, item_tables);
    golem.begin = golem.end = merc.end;
    if (!merc.has || merc.end + 3 > save.size() || save[merc.end] != std::byte{ 'k' } || save[merc.end + 1] != std::byte{ 'f' }) return golem;
    golem.has = true;
    golem.end = merc.end + 3;
    if (save[merc.end + 2] == std::byte{ 0 }) return golem;
    detail::Bits bits{ save, golem.end * 8, detail::save_version(save) };
    golem.item = detail::item(bits, item_tables);
    golem.end = bits.pos / 8;
    return golem;
}

std::vector<Item> parse_merc_items(std::span<const std::byte> save, const ItemTables& item_tables) {
    return parse_merc(save, item_tables).items;
}

}  // namespace d2d::d2s
